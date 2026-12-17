import PFAlignment from "@patternfly/patternfly/utilities/Alignment/alignment.css";

import { ToggleGroupEvent } from "#elements/ak-toggle-group";

import { WizardUpdateEvent } from "#components/ak-wizard/events";

import { ApplicationWizardProviderForm } from "#admin/applications/wizard/steps/providers/ApplicationWizardProviderForm";
import { WizardValidationRecord } from "#admin/applications/wizard/steps/providers/shared";
import {
    renderForm,
    type SetMode,
    type SetShowHttpBasic,
} from "#admin/providers/proxy/ProxyProviderFormForm";

import { ProxyMode, ProxyProvider } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-application-wizard-provider-for-proxy")
export class ApplicationWizardProxyProviderForm extends ApplicationWizardProviderForm<ProxyProvider> {
    static styles = [...super.styles, PFAlignment];

    label = msg("Configure Proxy Provider");

    @state()
    showHttpBasic = true;

    protected renderForm(provider: ProxyProvider, errors: WizardValidationRecord = {}) {
        const onSetMode: SetMode = (ev: ToggleGroupEvent<ProxyMode>) => {
            this.dispatchEvent(new WizardUpdateEvent({ ...this.wizard, proxyMode: ev.value }));
            // We deliberately chose not to make the forms "controlled," but we do need this form to
            // respond immediately to a state change in the wizard.
            requestAnimationFrame(() => this.requestUpdate());
        };

        const onSetShowHttpBasic: SetShowHttpBasic = (ev: Event) => {
            const el = ev.target as HTMLInputElement;
            this.showHttpBasic = el.checked;
        };

        return html`<h3 class="pf-c-wizard__main-title">${this.label}</h3>
            <form id="providerform" class="pf-c-form pf-m-horizontal" slot="form">
                ${renderForm({
                    provider,
                    errors,
                    args: {
                        mode: this.wizard.proxyMode ?? ProxyMode.Proxy,
                        onSetMode,
                        showHttpBasic: this.showHttpBasic,
                        onSetShowHttpBasic,
                    },
                })}
            </form>`;
    }

    render() {
        if (!(this.wizard.provider && this.wizard.errors)) {
            throw new Error("Proxy Provider Step received uninitialized wizard context.");
        }

        return this.renderForm(this.wizard.provider, this.wizard.errors?.provider);
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-wizard-provider-for-proxy": ApplicationWizardProxyProviderForm;
    }
}
