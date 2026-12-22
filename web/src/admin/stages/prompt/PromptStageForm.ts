import "#elements/ak-dual-select/ak-dual-select-dynamic-selected-provider";
import "#elements/forms/FormGroup";
import "#components/ak-text-input";
import "#elements/forms/HorizontalFormElement";
import {
    policiesProvider,
    policiesSelector,
    promptFieldsProvider,
    promptFieldsSelector,
} from "./PromptStageFormHelpers.js";

import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { SlottedTemplateResult } from "#elements/types";

import { BaseStageForm } from "#admin/stages/BaseStageForm";
import { PromptForm } from "#admin/stages/prompt/PromptForm";

import { PromptStage, StagesApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-stage-prompt-form")
export class PromptStageForm extends BaseStageForm<PromptStage> {
    protected endpoints = {
        load: (stageUuid: string) => aki(StagesApi).stagesPromptStagesRetrieve({ stageUuid }),
        create: (promptStageRequest: PromptStage) =>
            aki(StagesApi).stagesPromptStagesCreate({ promptStageRequest }),
        update: (stageUuid: string, promptStageRequest: PromptStage) =>
            aki(StagesApi).stagesPromptStagesUpdate({ stageUuid, promptStageRequest }),
    };

    protected override renderForm(): SlottedTemplateResult {
        return html`<p>
                ${msg(
                    html`Show arbitrary input fields to the user, for example during enrollment.
                        Data is saved in the flow context under the
                        <code class="ak-m-code-emphasis">prompt_data</code> variable.`,
                )}
            </p>
            <ak-text-input
                label=${msg("Stage Name", {
                    id: "stage.name.label",
                })}
                required
                name="name"
                value=${this.instance?.name || ""}
                placeholder=${msg("Type a name for this stage...", {
                    id: "stage.name.placeholder",
                })}
                ?autofocus=${!this.instance}
            ></ak-text-input>
            <ak-form-group open label="${msg("Stage-specific settings")}">
                <div class="pf-c-form">
                    <ak-form-element-horizontal label=${msg("Fields")} required name="fields">
                        <ak-dual-select-dynamic-selected
                            .provider=${promptFieldsProvider}
                            .selector=${promptFieldsSelector(this.instance?.fields)}
                            available-label="${msg("Available Fields")}"
                            selected-label="${msg("Selected Fields")}"
                        ></ak-dual-select-dynamic-selected>
                        ${
                            this.instance
                                ? html`<button
                                      type="button"
                                      aria-haspopup="dialog"
                                      class="pf-c-button pf-m-primary"
                                      ${PromptForm.asModalInvoker(
                                          { headline: msg("Create Prompt") },
                                          { size: PFSize.XLarge },
                                      )}
                                  >
                                      ${msg("Create")}
                                  </button>`
                                : nothing
                        }
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("Validation Policies")}
                        name="validationPolicies"
                    >
                        <ak-dual-select-dynamic-selected
                            .provider=${policiesProvider}
                            .selector=${policiesSelector(this.instance?.validationPolicies)}
                            available-label="${msg("Available Policies")}"
                            selected-label="${msg("Selected Policies")}"
                        ></ak-dual-select-dynamic-selected>
                        <p class="pf-c-form__helper-text">
                            ${msg(
                                "Selected policies are executed when the stage is submitted to validate the data.",
                            )}
                        </p>
                    </ak-form-element-horizontal>
                </div>
            </ak-form-group>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-stage-prompt-form": PromptStageForm;
    }
}
