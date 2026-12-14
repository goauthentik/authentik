import "#elements/forms/FormGroup";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";

import { ApplicationWizardProviderForm } from "#admin/applications/wizard/steps/providers/ApplicationWizardProviderForm";
import {
    renderForm,
    SAMLProviderConfigurationMode,
} from "#admin/providers/saml/SAMLProviderFormForm";

import {
    KeyTypeEnum,
    SAMLBindingsEnum,
    SAMLLogoutMethods,
    SAMLProvider,
    SAMLProviderRequest,
    CertificateKeyPair,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { customElement, state } from "@lit/reactive-element/decorators.js";
import { html } from "lit";

@customElement("ak-application-wizard-provider-for-saml")
export class ApplicationWizardProviderSamlForm extends ApplicationWizardProviderForm<SAMLProvider> {
    label = msg("Configure SAML Provider");

    @state()
    protected hasSigningKp = false;

    @state()
    protected hasEncryptionKp = false;

    @state()
    protected hasSlsUrl = false;

    @state()
    protected hasPostBinding = false;

    @state()
    protected logoutMethod: string = SAMLLogoutMethods.FrontchannelIframe;

    @state()
    protected signingKeyType: KeyTypeEnum | null = null;

    @state()
    protected selectedConfigurationMode: SAMLProviderConfigurationMode | null = null;

    /**
     * Contents of the selected metadata file. Reading a file is asynchronous while
     * {@linkcode formValues} is not, so the file is read as soon as it is selected.
     */
    @state()
    protected selectedMetadata: string | null = null;

    protected get metadata(): string | undefined {
        return (
            this.selectedMetadata ??
            (this.wizard.provider as Partial<SAMLProviderRequest> | undefined)?.metadata
        );
    }

    protected get configurationMode(): SAMLProviderConfigurationMode {
        if (this.selectedConfigurationMode) return this.selectedConfigurationMode;

        const provider = this.wizard.provider as Partial<SAMLProviderRequest> | undefined;

        if (provider?.metadataUrl) return SAMLProviderConfigurationMode.Metadata;

        if (provider?.metadata) return SAMLProviderConfigurationMode.MetadataFile;

        return SAMLProviderConfigurationMode.Manual;
    }

    get formValues() {
        const values = super.formValues;

        // Only the fields of the active mode are rendered, so make sure the values of the
        // other mode don't linger in the wizard state.
        const { configurationMode } = this;

        if (configurationMode !== SAMLProviderConfigurationMode.Metadata) {
            values.metadataUrl = "";
        }

        if (configurationMode !== SAMLProviderConfigurationMode.Manual) {
            values.acsUrl = "";
        }

        (values as Partial<SAMLProviderRequest>).metadata =
            configurationMode === SAMLProviderConfigurationMode.MetadataFile ? this.metadata : "";

        // If SLS binding is redirect, ensure logout method is not backchannel
        if (
            values.slsBinding === SAMLBindingsEnum.Redirect &&
            values.logoutMethod === SAMLLogoutMethods.Backchannel
        ) {
            return {
                ...values,
                logoutMethod: SAMLLogoutMethods.FrontchannelIframe,
            };
        }

        return values;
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
            this.logoutMethod = target.value;
        };

        const setMetadataFile = async (ev: Event) => {
            const file = (ev.target as HTMLInputElement).files?.[0];

            this.selectedMetadata = file ? await file.text() : null;
        };

        return html`<h3 class="pf-c-wizard__main-title">${this.label}</h3>
            <form id="providerform" class="pf-c-form pf-m-horizontal" slot="form">
                ${renderForm({
                    provider: this.wizard.provider,
                    errors: this.wizard.errors?.provider,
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
                        this.selectedConfigurationMode = mode;
                    },
                    // A file read on an earlier visit to this step is kept in the wizard
                    // state, while the file input itself starts out empty again.
                    hasMetadataFile: !this.selectedMetadata && !!this.metadata,
                    setMetadataFile,
                })}
            </form>`;
    }

    render() {
        if (!(this.wizard.provider && this.wizard.errors)) {
            throw new Error("SAML Provider Step received uninitialized wizard context.");
        }

        return this.renderForm();
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-wizard-provider-for-saml": ApplicationWizardProviderSamlForm;
    }
}
