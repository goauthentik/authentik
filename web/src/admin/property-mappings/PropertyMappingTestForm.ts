import "#elements/CodeEditor";
import "#elements/forms/HorizontalFormElement";
import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { Form } from "#elements/forms/Form";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";

import { AKLabel } from "#components/ak-label";
import { AKSearchSelect } from "#components/ak-search-select-field";

import { groupSource, userSource } from "#admin/common/search-sources";

import {
    Group,
    PropertyMapping,
    PropertymappingsApi,
    PropertyMappingTestExample,
    PropertyMappingTestRequest,
    PropertyMappingTestResult,
    User,
} from "@goauthentik/api";

import YAML from "yaml";

import { msg } from "@lit/localize";
import { html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";
import { createRef, ref } from "lit/directives/ref.js";

@customElement("ak-property-mapping-test-form")
export class PropertyMappingTestForm extends Form<PropertyMappingTestRequest> {
    public static verboseName = msg("Property Mapping");
    public static verboseNamePlural = msg("Property Mappings");
    public static createLabel = msg("Test");

    public override cancelable = true;
    public override size = PFSize.XLarge;

    #api = aki(PropertymappingsApi);

    protected override formatSubmitLabel(submitLabel?: string | null): string {
        return submitLabel || msg("Run Test");
    }

    @property({ attribute: false })
    public mapping: PropertyMapping | null = null;

    @property({ attribute: false })
    public result: PropertyMappingTestResult | null = null;

    /**
     * The current user and group selection, and the context last put into the editor.
     *
     * The editor is bound to the YAML text of `context`, so it is only reset when that text
     * changes and edits made in the editor survive other re-renders.
     */
    @property({ attribute: false })
    public request: PropertyMappingTestRequest | null = null;

    /**
     * Example contexts the server offers for this mapping's type. Empty when it offers none.
     */
    @state()
    protected examples: PropertyMappingTestExample[] = [];

    #contextEditorRef = createRef<HTMLElementTagNameMap["ak-code-editor"]>();

    public override getSuccessMessage(): string {
        return msg("Successfully sent test-request.");
    }

    public override willUpdate(changedProperties: PropertyValues<this>): void {
        super.willUpdate(changedProperties);

        if (changedProperties.has("mapping")) {
            this.examples = [];

            // A result belongs to the mapping it was run against.
            if (changedProperties.get("mapping")) {
                this.result = null;
            }

            if (this.mapping) {
                this.#fetchExamples(this.mapping.pk);
            }
        }
    }

    #fetchExamples(pmUuid: string): void {
        this.#api
            .propertymappingsAllTestExamplesList({ pmUuid })
            .then((examples) => {
                // Ignore a late response for a mapping that has since been replaced.
                if (this.mapping?.pk !== pmUuid) return;

                this.examples = examples;
            })
            .catch((error: unknown) => {
                if (this.mapping?.pk !== pmUuid) return;

                return showAPIErrorMessage(error);
            });
    }

    protected override async send(
        data: PropertyMappingTestRequest,
    ): Promise<PropertyMappingTestResult> {
        this.result = await this.#api.propertymappingsAllTestCreate({
            pmUuid: this.mapping?.pk || "",
            propertyMappingTestRequest: data,
            formatResult: true,
        });

        return this.result;
    }

    public get verboseName(): string | null {
        return this.mapping?.verboseName || null;
    }

    public get verboseNamePlural(): string | null {
        return this.mapping?.verboseNamePlural || null;
    }

    /**
     * Replace the context with a copy of the example, keeping the user and group selection.
     *
     * The editor is also reset directly: choosing the same example again leaves the bound YAML
     * text unchanged, but should still discard edits made since.
     */
    #applyExample(example: PropertyMappingTestExample): void {
        const context = structuredClone(example.context);

        this.request = { ...this.request, context };

        if (this.#contextEditorRef.value) {
            this.#contextEditorRef.value.value = context;
        }
    }

    #userChangeListener = (event: SearchSelectChangeEvent<User>): void => {
        this.request = { ...this.request, user: event.detail.value?.pk ?? null };
    };

    #groupChangeListener = (event: SearchSelectChangeEvent<Group>): void => {
        this.request = { ...this.request, group: event.detail.value?.pk ?? null };
    };

    protected renderResult(): SlottedTemplateResult {
        return html`<ak-form-element-horizontal>
            ${AKLabel(
                {
                    slot: "label",
                    className: "pf-c-form__group-label",
                    htmlFor: "result",
                },
                msg("Result"),
            )}
            ${
                this.result?.successful
                    ? html`<ak-code-editor
                          id="result"
                          mode="javascript"
                          readonly
                          value="${ifDefined(this.result?.result)}"
                      >
                      </ak-code-editor>`
                    : html`<div class="pf-c-form__group-label">
                          <div class="c-form__horizontal-group">
                              <span class="pf-c-form__label-text">
                                  <pre>${this.result?.result}</pre>
                              </span>
                          </div>
                      </div>`
            }
        </ak-form-element-horizontal>`;
    }

    protected renderExamples(): SlottedTemplateResult {
        if (!this.examples.length) {
            return nothing;
        }

        // Not a named field, so the examples are never serialized into the request.
        return html`<ak-form-element-horizontal>
            ${AKLabel(
                {
                    slot: "label",
                    className: "pf-c-form__group-label",
                    id: "property-mapping-test-examples-label",
                },
                msg("Example Context Data", { id: "property-mappings.test.examples.label" }),
            )}
            <div
                class="pf-l-flex pf-m-space-items-sm"
                role="group"
                aria-labelledby="property-mapping-test-examples-label"
                aria-describedby="property-mapping-test-examples-description"
            >
                ${this.examples.map(
                    (example) =>
                        html`<button
                            type="button"
                            class="pf-c-button pf-m-secondary"
                            @click=${() => this.#applyExample(example)}
                        >
                            ${example.name}
                        </button>`,
                )}
            </div>
            <p class="pf-c-form__helper-text" id="property-mapping-test-examples-description">
                ${msg(
                    "Sources pass their own variables to property mappings when they create or update users and groups. Choose an example to fill the context with variables in the shape this source provides.",
                    { id: "property-mappings.test.examples.description" },
                )}
            </p>
        </ak-form-element-horizontal>`;
    }

    protected override renderForm(): SlottedTemplateResult {
        const { user, group, context } = this.request ?? {};

        return html`<ak-form-element-horizontal label=${msg("User")} name="user">
                ${AKSearchSelect({
                    name: "user",
                    source: userSource,
                    placeholder: msg("Select a user..."),
                    value: user?.toString(),
                    blankable: true,
                    onChange: this.#userChangeListener,
                })}
            </ak-form-element-horizontal>
            <ak-form-element-horizontal label=${msg("Group")} name="group">
                ${AKSearchSelect({
                    name: "group",
                    source: groupSource,
                    placeholder: msg("Select a group..."),
                    value: group,
                    blankable: true,
                    onChange: this.#groupChangeListener,
                })}
            </ak-form-element-horizontal>
            ${this.renderExamples()}

            <ak-form-element-horizontal name="context">
                ${AKLabel(
                    {
                        slot: "label",
                        className: "pf-c-form__group-label",
                        htmlFor: "context",
                    },
                    msg("Context"),
                )}
                <ak-code-editor
                    ${ref(this.#contextEditorRef)}
                    id="context"
                    mode="yaml"
                    .value=${YAML.stringify(context ?? {})}
                >
                </ak-code-editor>
            </ak-form-element-horizontal>
            ${this.result ? this.renderResult() : null}`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-property-mapping-test-form": PropertyMappingTestForm;
    }
}
