import "#elements/EmptyState";
import "#elements/forms/FormPage";
import { aki } from "#common/api/client";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";

import { AKElement } from "#elements/Base";
import { SlottedTemplateResult } from "#elements/types";
import { StrictUnsafe } from "#elements/utils/unsafe";

import { loadProviderForm, type ProviderFormComponent } from "#admin/providers/provider-forms";
import { ProviderRoutes } from "#admin/providers/provider.routes";

import { Provider, ProvidersApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";

/**
 * The edit screen for a provider of any type.
 *
 * Which form edits a provider is the server's call — it comes back as the object's `component` —
 * so this page fetches the provider, loads that form's module, and hands the form its primary
 * key. The form itself is the same one the modal shows.
 */
@customElement("ak-provider-edit-page")
export class ProviderEditPage extends AKElement {
    /**
     * Render into the light DOM so the PatternFly page styles cascade.
     */
    protected override createRenderRoot(): HTMLElement | DocumentFragment {
        return this;
    }

    @property({ type: Number, attribute: "provider-id" })
    public providerId?: number;

    @state()
    private provider: Provider | null = null;

    /**
     * The form's tag name, once its module has been loaded and the element is registered.
     */
    @state()
    private component: ProviderFormComponent | null = null;

    @state()
    private error: APIError | TypeError | null = null;

    protected override willUpdate(changedProperties: PropertyValues<this>): void {
        if (changedProperties.has("providerId")) {
            this.provider = null;
            this.component = null;
            this.error = null;

            this.#load();
        }
    }

    async #load(): Promise<void> {
        const { providerId } = this;

        if (providerId === undefined) return;

        try {
            const provider = await aki(ProvidersApi).providersAllRetrieve({ id: providerId });

            // The form element has to be registered before the template names its tag.
            this.component = await loadProviderForm(provider.component);
            this.provider = provider;
        } catch (error) {
            this.error = error instanceof TypeError ? error : await parseAPIResponseError(error);
        }
    }

    protected renderError(error: APIError | TypeError): SlottedTemplateResult {
        const detail = error instanceof TypeError ? error.message : pluckErrorDetail(error);

        return html`<ak-empty-state icon="pf-icon-warning-triangle">
            <span>${msg("This provider could not be opened for editing.")}</span>
            <span slot="body">${detail}</span>
        </ak-empty-state>`;
    }

    protected override render(): SlottedTemplateResult {
        const { error, provider, component } = this;

        if (error) return this.renderError(error);

        if (!provider || !component) {
            return html`<ak-empty-state loading full-height></ak-empty-state>`;
        }

        const viewHref = ProviderRoutes.view.href({ id: provider.pk });

        return html`<ak-form-page
            page-title=${msg(str`Update ${provider.name}`, { id: "providers.edit.page-title" })}
            page-icon="pf-icon pf-icon-integration"
            cancel-href=${viewHref}
            .successHref=${viewHref}
        >
            ${StrictUnsafe(component, { instancePk: provider.pk })}
        </ak-form-page>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-edit-page": ProviderEditPage;
    }
}
