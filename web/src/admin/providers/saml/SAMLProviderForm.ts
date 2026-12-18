import { renderForm } from "./SAMLProviderFormForm.js";

import { aki } from "#common/api/client";

import type { ToggleGroupEvent } from "#elements/ak-toggle-group";
import type { RadioChangeEventDetail } from "#elements/forms/Radio";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";

import { BaseProviderForm } from "#admin/providers/BaseProviderForm";

import {
    KeyTypeEnum,
    ProvidersApi,
    SAMLBindingsEnum,
    SAMLLogoutMethods,
    SAMLProvider,
    CertificateKeyPair,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-provider-saml-form")
export class SAMLProviderFormPage extends BaseProviderForm<SAMLProvider> {
    @state()
    protected hasSigningKp = false;

    @state()
    protected hasEncryptionKp = false;

    /** Bumped to re-create the key mode radios, so they go back to the current mode. */
    @state()
    protected keyModeRevision = 0;

    @state()
    protected configurationMode: ProviderConfigurationMode = "manual";

    @state()
    protected verificationKeyMode: "kp" | "ring" = "kp";

    @state()
    protected encryptionKeyMode: "kp" | "ring" = "kp";

    @state()
    protected signingKeyMode: "kp" | "ring" = "kp";

    @state()
    protected hasSlsUrl = false;

    @state()
    protected hasPostBinding = false;

    @state()
    protected logoutMethod: SAMLLogoutMethods = SAMLLogoutMethods.FrontchannelIframe;

    public override reset(): void {
        super.reset();

        this.hasSigningKp = false;
        this.hasEncryptionKp = false;
        this.hasSlsUrl = false;
        this.hasPostBinding = false;
        this.logoutMethod = SAMLLogoutMethods.FrontchannelIframe;
    }

    @state()
    protected signingKeyType: KeyTypeEnum | null = null;

    async loadInstance(pk: number): Promise<SAMLProvider> {
        const provider = await aki(ProvidersApi).providersSamlRetrieve({
            id: pk,
        });

        this.hasSigningKp = !!provider.signingKp;
        this.hasEncryptionKp = !!provider.encryptionKp;
        this.hasSlsUrl = !!provider.slsUrl;
        this.configurationMode = provider.metadataUrl ? "metadata" : "manual";
        this.hasPostBinding = provider.slsBinding === SAMLBindingsEnum.Post;
        this.logoutMethod = provider.logoutMethod ?? SAMLLogoutMethods.FrontchannelIframe;

        this.signingKeyMode = provider.signingKp ? "kp" : provider.signingKpRing ? "ring" : "kp";

        this.verificationKeyMode = provider.verificationKp
            ? "kp"
            : provider.verificationKpRing
              ? "ring"
              : "kp";

        this.encryptionKeyMode = provider.encryptionKp
            ? "kp"
            : provider.encryptionKpRing
              ? "ring"
              : "kp";

        return provider;
    }

    protected keyModeOf(usage: KeyUsage): KeyMode {
        switch (usage) {
            case "signing":
                return this.signingKeyMode;
            case "verification":
                return this.verificationKeyMode;
            case "encryption":
                return this.encryptionKeyMode;
        }
    }

    protected setKeyModeOf(usage: KeyUsage, mode: KeyMode): void {
        switch (usage) {
            case "signing":
                this.signingKeyMode = mode;
                this.hasSigningKp = mode === "kp" && !!this.instance?.signingKp;
                break;
            case "verification":
                this.verificationKeyMode = mode;
                break;
            case "encryption":
                this.encryptionKeyMode = mode;
                break;
        }
    }

    protected boundRingOf(usage: KeyUsage): string | null | undefined {
        switch (usage) {
            case "signing":
                return this.instance?.signingKpRing;
            case "verification":
                return this.instance?.verificationKpRing;
            case "encryption":
                return this.instance?.encryptionKpRing;
        }
    }

    /**
     * Switching a usage from its key ring to a single keypair unlinks the ring, and saving
     * deletes it (its keys stay). Ask first when a ring is actually bound.
     */
    protected keyModeChanged(usage: KeyUsage, next: KeyMode): void {
        const unlinksRing =
            next === "kp" && this.keyModeOf(usage) === "ring" && !!this.boundRingOf(usage);

        const confirmed =
            !unlinksRing ||
            window.confirm(
                msg(
                    "Switching to a single keypair removes this provider's key ring when you save. The keys stay in the certificate list. Continue?",
                ),
            );

        if (confirmed) {
            this.setKeyModeOf(usage, next);
        } else {
            // The radio already shows the clicked option. Re-create it on the current mode.
            this.keyModeRevision += 1;
        }
    }

    async send(data: SAMLProvider): Promise<SAMLProvider> {
        // If SLS binding is redirect, ensure logout method is not backchannel
        if (
            data.slsBinding === SAMLBindingsEnum.Redirect &&
            data.logoutMethod === SAMLLogoutMethods.Backchannel
        ) {
            data.logoutMethod = SAMLLogoutMethods.FrontchannelIframe;
        }

        if (this.signingKeyMode === "kp") {
            data.signingKpRing = null;
        } else {
            data.signingKp = null;
        }

        if (this.verificationKeyMode === "kp") {
            data.verificationKpRing = null;
        } else {
            data.verificationKp = null;
        }

        if (this.encryptionKeyMode === "kp") {
            data.encryptionKpRing = null;
        } else {
            data.encryptionKp = null;
        }

        // Only the fields of the active mode are rendered, so the metadata URL is cleared
        // explicitly in manual mode, otherwise it would keep updating the provider.
        if (this.configurationMode !== "metadata") {
            data.metadataUrl = "";
        }

        const metadataFile =
            this.renderRoot
                .querySelector<HTMLInputElement>('input[type="file"][name="metadataFile"]')
                ?.files?.item(0) ?? null;

        const saved = this.instance
            ? await aki(ProvidersApi).providersSamlUpdate({
                  id: this.instance.pk,
                  sAMLProviderRequest: data,
              })
            : await aki(ProvidersApi).providersSamlCreate({
                  sAMLProviderRequest: data,
              });

        // A metadata file is applied once, after the settings are saved.
        if (metadataFile) {
            await aki(ProvidersApi).providersSamlImportMetadataCreate({
                provider: saved.pk,
                name: saved.name,
                file: metadataFile,
                signingCertificate: data.metadataTrustKp || undefined,
            });
        }

        return saved;
    }

    renderForm() {
        const setHasSigningKp = ({ detail }: SearchSelectChangeEvent<CertificateKeyPair>) => {
            this.hasSigningKp = !!detail.value;
            this.signingKeyType = detail.value?.keyType ?? KeyTypeEnum.Rsa;
        };

        const setHasEncryptionKp = ({ detail }: SearchSelectChangeEvent<CertificateKeyPair>) => {
            this.hasEncryptionKp = !!detail.value;
        };

        const setHasSlsUrl = (ev: Event) => {
            const akTextInput = ev.currentTarget as HTMLElement & { value?: string };

            if (!akTextInput) return;

            const value = akTextInput.value || "";
            this.hasSlsUrl = !!value;
        };

        const setSlsBinding = (ev: Event) => {
            const target = ev.target as HTMLInputElement;
            this.hasPostBinding = target.value === SAMLBindingsEnum.Post;

            // If switching to redirect binding, change logout method from backchannel if needed
            if (
                target.value === SAMLBindingsEnum.Redirect &&
                this.logoutMethod === SAMLLogoutMethods.Backchannel
            ) {
                this.logoutMethod = SAMLLogoutMethods.FrontchannelIframe;
            }
        };

        const setLogoutMethod = (ev: Event) => {
            const target = ev.target as HTMLInputElement;
            this.logoutMethod = target.value as SAMLLogoutMethods;
        };

        const modeFrom = (ev: Event) =>
            (ev as CustomEvent<RadioChangeEventDetail<KeyMode>>).detail.value;

        const setSigningKeyMode = (ev: Event) => this.keyModeChanged("signing", modeFrom(ev));

        const setVerificationKeyMode = (ev: Event) =>
            this.keyModeChanged("verification", modeFrom(ev));

        const setEncryptionKeyMode = (ev: Event) => this.keyModeChanged("encryption", modeFrom(ev));

        return renderForm({
            provider: this.instance,
            setHasSigningKp,
            hasSigningKp: this.hasSigningKp,
            signingKeyType: this.signingKeyType,
            setHasEncryptionKp,
            hasEncryptionKp: this.hasEncryptionKp,
            setHasSlsUrl,
            hasSlsUrl: this.hasSlsUrl,
            setSlsBinding,
            hasPostBinding: this.hasPostBinding,
            logoutMethod: this.logoutMethod,
            setLogoutMethod,

            signingKeyMode: this.signingKeyMode,
            setSigningKeyMode,
            verificationKeyMode: this.verificationKeyMode,
            setVerificationKeyMode,
            encryptionKeyMode: this.encryptionKeyMode,
            setEncryptionKeyMode,
            keyModeRevision: this.keyModeRevision,
            configurationMode: this.configurationMode,
            setConfigurationMode: (ev: Event) => {
                this.configurationMode = (ev as ToggleGroupEvent<ProviderConfigurationMode>).value;
            },
        });
    }
}

type KeyMode = "kp" | "ring";

type KeyUsage = "signing" | "verification" | "encryption";

type ProviderConfigurationMode = "manual" | "metadata" | "file";

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-saml-form": SAMLProviderFormPage;
    }
}
