import "#elements/wizard/RoutedWizardPage";
import { aki } from "#common/api/client";

import { AKElement } from "#elements/Base";
import { AKFormSubmittedEvent } from "#elements/forms/events";
import type { Form } from "#elements/forms/Form";
import { navigate } from "#elements/router/core/navigation";
import { SlottedTemplateResult } from "#elements/types";
import type { RoutedWizardPage } from "#elements/wizard/RoutedWizardPage";

import { loadProviderForm } from "#admin/providers/provider-forms";
import {
    type ProviderWizardState,
    ProviderWizard,
    selectedProviderType,
} from "#admin/providers/provider-wizard";
import { ProviderRoutes } from "#admin/providers/provider.routes";

import { Provider, ProvidersApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement } from "lit/decorators.js";
import { createRef, ref, type Ref } from "lit/directives/ref.js";

/**
 * The provider creation wizard, as a page.
 *
 * The page owns everything the wizard definition cannot be pure about: fetching the type list,
 * loading the chosen type's form module, and submitting that form when the last step is finished.
 */
@customElement("ak-provider-wizard-page")
export class ProviderWizardPage extends AKElement {
    /**
     * Render into the light DOM so the PatternFly page styles cascade.
     */
    protected override createRenderRoot(): HTMLElement | DocumentFragment {
        return this;
    }

    public readonly wizard = ProviderWizard;

    #wizardRef: Ref<RoutedWizardPage<ProviderWizardState>> = createRef();

    /**
     * The provider the form created, captured on its way past.
     */
    #created: Provider | null = null;

    public override connectedCallback(): void {
        super.connectedCallback();

        this.addEventListener(AKFormSubmittedEvent.eventName, this.#submittedListener);

        this.#loadTypes();
    }

    public override disconnectedCallback(): void {
        this.removeEventListener(AKFormSubmittedEvent.eventName, this.#submittedListener);

        super.disconnectedCallback();
    }

    #submittedListener = (event: Event): void => {
        this.#created = (event as AKFormSubmittedEvent<Provider>).response;
    };

    /**
     * Read and clear what the form last created.
     */
    #takeCreated(): Provider | null {
        const created = this.#created;

        this.#created = null;

        return created;
    }

    get #host(): RoutedWizardPage<ProviderWizardState> | null {
        return this.#wizardRef.value ?? null;
    }

    async #loadTypes(): Promise<void> {
        const types = await aki(ProvidersApi).providersAllTypesList();

        this.#host?.patch({ types });
    }

    /**
     * Load the form module for whichever type is now chosen.
     *
     * The step renders a loading state until this lands, so the phase stays in the rail either
     * way rather than appearing once the module arrives.
     */
    #stateListener = async (state: ProviderWizardState): Promise<void> => {
        const type = selectedProviderType(state);

        // A URL can name any type at all. Once the real list is in, one that is not on it is
        // not an answer, and dropping it walks the wizard back to the choice.
        if (state.typeName && state.types.length && !type) {
            this.#host?.patch({ typeName: null, formComponent: null });

            return;
        }

        if (!type || state.formComponent === type.component) return;

        try {
            const component = await loadProviderForm(type.component);

            this.#host?.patch({ formComponent: component });
        } catch (error) {
            this.#host?.patch({ formComponent: null });

            throw error;
        }
    };

    /**
     * Submit the form the configuration step rendered, then open what it created.
     */
    #submit = async (state: ProviderWizardState): Promise<void> => {
        const { formComponent } = state;

        if (!formComponent) return;

        const form = this.#host?.queryStep<Form>(formComponent);

        if (!form) {
            throw new Error(`The ${formComponent} step is not on screen.`);
        }

        this.#takeCreated();

        await form.submit(
            new SubmitEvent("submit", { submitter: form, cancelable: true, bubbles: true }),
        );

        const created = this.#takeCreated();

        if (!created) return;

        navigate(ProviderRoutes.view.href({ id: created.pk }), { force: true });
    };

    protected override render(): SlottedTemplateResult {
        return html`<section class="pf-c-page__main-section pf-m-light">
            <ak-routed-wizard
                ${ref(this.#wizardRef)}
                page-title=${msg("New provider", { id: "providers.wizard.page-title" })}
                page-icon="pf-icon pf-icon-integration"
                cancel-href=${ProviderRoutes.list.href()}
                submit-label=${msg("Create", { id: "providers.wizard.submit" })}
                .wizard=${this.wizard}
                .onState=${this.#stateListener}
                .submit=${this.#submit}
            ></ak-routed-wizard>
        </section>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-wizard-page": ProviderWizardPage;
    }
}
