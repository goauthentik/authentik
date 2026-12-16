import "#elements/wizard/TypeCreateWizardPage";
import "#elements/EmptyState";
import { StrictUnsafe } from "#elements/utils/unsafe";
import { defineWizard } from "#elements/wizard/define";
import { TypeCreateWizardPageLayouts } from "#elements/wizard/TypeCreateWizardPage";

import type { TypeCreate } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";

export interface ProviderWizardState {
    /**
     * The provider types the server offers, loaded by the page.
     */
    types: TypeCreate[];

    /**
     * The chosen type's `modelName`. The one answer that decides what follows, and so the one
     * answer the URL carries.
     */
    typeName: string | null;

    /**
     * The chosen type's form, once its module has been loaded and the element is registered.
     */
    formComponent: string | null;
}

export const emptyProviderWizardState = (): ProviderWizardState => ({
    types: [],
    typeName: null,
    formComponent: null,
});

export function selectedProviderType(state: ProviderWizardState): TypeCreate | null {
    return state.types.find((type) => type.modelName === state.typeName) ?? null;
}

/**
 * Creating a provider: choose a type, then fill in the form that type calls for.
 *
 * Both phases are declared up front, so "Configuration" is in the rail before a type has been
 * chosen — pending rather than absent. The type is a path segment, which is what makes
 * `/core/providers/new/oauth2provider` skip the choice and open the form.
 */
export const ProviderWizard = defineWizard<ProviderWizardState>({
    id: "provider-create",
    initialState: emptyProviderWizardState,
    phases: [
        {
            id: "type",
            label: msg("Choose type", { id: "providers.wizard.phase.type" }),
            steps: () => [
                {
                    id: "type",
                    label: () => msg("Choose type", { id: "providers.wizard.step.type" }),
                    url: {
                        kind: "path",
                        read: (state) => state.typeName ?? undefined,
                        write: (state, value) => ({ ...state, typeName: value }),
                    },
                    complete: (state) => !!state.typeName,
                    render: ({ state, update }) =>
                        html`<ak-wizard-page-type-create
                            .types=${state.types}
                            .selectedType=${selectedProviderType(state)}
                            layout=${TypeCreateWizardPageLayouts.grid}
                            @ak-type-create-select=${(event: CustomEvent<TypeCreate | null>) =>
                                update({ typeName: event.detail?.modelName ?? null })}
                        ></ak-wizard-page-type-create>`,
                },
            ],
        },

        {
            id: "configure",
            label: msg("Configuration", { id: "providers.wizard.phase.configure" }),
            // Pending until a type is chosen: what this phase contains is that choice's answer.
            steps: (state) => {
                if (!state.typeName) return [];

                return [
                    {
                        id: "configure",
                        label: (current) =>
                            selectedProviderType(current)?.name ??
                            msg("Configuration", { id: "providers.wizard.step.configure" }),
                        render: ({ state: current }) =>
                            current.formComponent
                                ? StrictUnsafe(current.formComponent)
                                : html`<ak-empty-state loading></ak-empty-state>`,
                    },
                ];
            },
        },
    ],
});
