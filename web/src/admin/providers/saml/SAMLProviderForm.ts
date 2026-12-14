import { renderForm, SAMLProviderConfigurationMode } from "./SAMLProviderFormForm.js";

import { aki } from "#common/api/client";
import { SentryIgnoredError } from "#common/sentry/error";

import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";

import { BaseProviderForm } from "#admin/providers/BaseProviderForm";

import {
    KeyTypeEnum,
    ProvidersApi,
    SAMLBindingsEnum,
    SAMLLogoutMethods,
    SAMLProvider,
    SAMLProviderRequest,
    CertificateKeyPair,
} from "@goauthentik/api";

import { customElement, state } from "lit/decorators.js";

@customElement("ak-provider-saml-form")
export class SAMLProviderFormPage extends BaseProviderForm<SAMLProvider> {
    @state()
    protected hasSigningKp = false;

    @state()
    protected hasEncryptionKp = false;

    @state()
    protected hasSlsUrl = false;

    @state()
    protected hasPostBinding = false;

    @state()
    protected logoutMethod: SAMLLogoutMethods = SAMLLogoutMethods.FrontchannelIframe;

    @state()
    protected configurationMode = SAMLProviderConfigurationMode.Manual;

    public override reset(): void {
        super.reset();

        this.configurationMode = SAMLProviderConfigurationMode.Manual;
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
        this.hasPostBinding = provider.slsBinding === SAMLBindingsEnum.Post;
        this.logoutMethod = provider.logoutMethod ?? SAMLLogoutMethods.FrontchannelIframe;

        this.configurationMode = provider.metadataUrl
            ? SAMLProviderConfigurationMode.Metadata
            : SAMLProviderConfigurationMode.Manual;

        return provider;
    }

    async send(data: SAMLProvider & Pick<SAMLProviderRequest, "metadata">): Promise<SAMLProvider> {
        // If SLS binding is redirect, ensure logout method is not backchannel
        if (
            data.slsBinding === SAMLBindingsEnum.Redirect &&
            data.logoutMethod === SAMLLogoutMethods.Backchannel
        ) {
            data.logoutMethod = SAMLLogoutMethods.FrontchannelIframe;
        }

        // Only the fields of the active mode are rendered, so the metadata URL has to be
        // cleared explicitly, otherwise the manual settings would keep being overwritten.
        if (this.configurationMode !== SAMLProviderConfigurationMode.Metadata) {
            data.metadataUrl = "";
        }

        if (this.configurationMode === SAMLProviderConfigurationMode.MetadataFile) {
            const file = this.files().get("metadata");

            if (!file) {
                throw new SentryIgnoredError("No form data");
            }

            // The ACS URL isn't rendered in this mode, and is filled in from the metadata.
            data.metadata = await file.text();
        }

        if (this.instance) {
            return aki(ProvidersApi).providersSamlUpdate({
                id: this.instance.pk,
                sAMLProviderRequest: data,
            });
        }

        return aki(ProvidersApi).providersSamlCreate({
            sAMLProviderRequest: data,
        });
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
            configurationMode: this.configurationMode,
            setConfigurationMode: (mode) => {
                this.configurationMode = mode;
            },
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-saml-form": SAMLProviderFormPage;
    }
}
