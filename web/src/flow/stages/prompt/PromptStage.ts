import "#elements/ak-divider";
import "#flow/components/ak-flow-card";
import PFAlert from "@patternfly/patternfly/components/Alert/alert.css";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCheck from "@patternfly/patternfly/components/Check/check.css";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFForm from "@patternfly/patternfly/components/Form/form.css";
import PFFormControl from "@patternfly/patternfly/components/FormControl/form-control.css";
import PFInputGroup from "@patternfly/patternfly/components/InputGroup/input-group.css";
import PFLogin from "@patternfly/patternfly/components/Login/login.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";

import { WithCapabilitiesConfig } from "#elements/mixins/capabilities";
import "#flow/components/ak-prompt-showable-password";

import { SlottedTemplateResult } from "#elements/types";

import { AKFormErrors } from "#components/ak-field-errors";
import { AKLabel } from "#components/ak-label";

import { ShowablePasswordStyles } from "#flow/components/ak-prompt-showable-password";
import { BaseStage } from "#flow/stages/base";
import { LocalePrompt } from "#flow/stages/prompt/components/locale";

import {
    CapabilitiesEnum,
    PromptChallenge,
    PromptChallengeResponseRequest,
    PromptTypeEnum,
    StagePrompt,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { css, CSSResult, html } from "lit";
import { customElement } from "lit/decorators.js";
import { unsafeHTML } from "lit/directives/unsafe-html.js";

// Fixes horizontal rule <hr> warning in select dropdowns.

/**
 * @property {PromptChallenge} challenge - The challenge provided to this stage.
 * @property {StageHost} host - The host managing this stage.
 */
@customElement("ak-stage-prompt")
export class PromptStage extends WithCapabilitiesConfig(
    BaseStage<PromptChallenge, PromptChallengeResponseRequest>,
) {
    static shadowRootOptions: ShadowRootInit = BaseStage.shadowRootOptions;

    static styles: CSSResult[] = [
        PFLogin,
        PFAlert,
        PFContent,
        PFForm,
        PFFormControl,
        PFInputGroup,
        PFTitle,
        PFButton,
        PFCheck,
        ShowablePasswordStyles,
        css`
            textarea {
                min-height: 4em;
                max-height: 15em;
                resize: vertical;
            }
        `,
    ];

    protected isAlertPromptType(prompt: StagePrompt): boolean {
        return (
            prompt.type === PromptTypeEnum.AlertInfo ||
            prompt.type === PromptTypeEnum.AlertWarning ||
            prompt.type === PromptTypeEnum.AlertDanger
        );
    }

    protected renderPromptAlert(
        prompt: StagePrompt,
        level: "info" | "warning" | "danger",
        icon: string,
    ): SlottedTemplateResult {
        return html`<div class="pf-c-alert pf-m-${level} pf-m-inline">
            <div class="pf-c-alert__icon">
                <i class="fas fa-fw ${icon}" aria-hidden="true"></i>
            </div>
            ${prompt.label ? html`<h4 class="pf-c-alert__title">${prompt.label}</h4>` : null}
            <div class="pf-c-alert__description pf-c-content">
                ${unsafeHTML(prompt.initialValue)}
            </div>
        </div>`;
    }

    protected renderPromptInner(prompt: StagePrompt): SlottedTemplateResult {
        const fieldId = `field-${prompt.fieldKey}`;

        switch (prompt.type) {
            case PromptTypeEnum.Text:
                return html`<input
                    type="text"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    autocomplete="off"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.TextArea:
                return html`<textarea
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    autocomplete="off"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                >
${prompt.initialValue}</textarea>`;
            case PromptTypeEnum.TextReadOnly:
                return html`<input
                    type="text"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    readonly
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.TextAreaReadOnly:
                return html`<textarea
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    readonly
                >
${prompt.initialValue}</textarea>`;
            case PromptTypeEnum.Username:
                return html`<input
                    type="text"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    autocomplete="username"
                    spellcheck="false"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.Email:
                return html`<input
                    type="email"
                    id=${fieldId}
                    autocomplete="email"
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.Password:
                return html`<input
                    type="password"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    autocomplete="new-password"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                />`;
            case PromptTypeEnum.PasswordViewable:
                return html`<ak-prompt-showable-password
                    fieldid=${fieldId}
                    fieldkey="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    ?required=${prompt.required}
                ></ak-prompt-showable-password>`;
            case PromptTypeEnum.Number:
                return html`<input
                    type="number"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.Date:
                return html`<input
                    type="date"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.DateTime:
                return html`<input
                    type="datetime"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.File:
                return html`<input
                    type="file"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    placeholder="${prompt.placeholder}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                    value="${prompt.initialValue}"
                />`;
            case PromptTypeEnum.Separator:
                return html`<ak-divider>${prompt.placeholder}</ak-divider>`;
            case PromptTypeEnum.Hidden:
                return html`<input
                    type="hidden"
                    id=${fieldId}
                    name="${prompt.fieldKey}"
                    value="${prompt.initialValue}"
                    class="pf-c-form-control"
                    ?required=${prompt.required}
                />`;
            case PromptTypeEnum.Static:
                return html`<p>${unsafeHTML(prompt.initialValue)}</p>`;
            case PromptTypeEnum.AlertInfo:
                return this.renderPromptAlert(prompt, "info", "fa-info-circle");
            case PromptTypeEnum.AlertWarning:
                return this.renderPromptAlert(prompt, "warning", "fa-exclamation-triangle");
            case PromptTypeEnum.AlertDanger:
                return this.renderPromptAlert(prompt, "danger", "fa-exclamation-circle");
            case PromptTypeEnum.Dropdown:
                return html`<select class="pf-c-form-control" name="${prompt.fieldKey}">
                    ${prompt.choices?.map((choice) => {
                        return html`<option
                            value="${choice.value}"
                            ?selected=${prompt.initialValue === choice.value}
                        >
                            ${choice.label}
                        </option>`;
                    })}
                </select>`;
            case PromptTypeEnum.RadioButtonGroup:
                return html`${(prompt.choices || []).map((choice) => {
                    const id = `${prompt.fieldKey}-${choice.value}`;

                    return html`<div class="pf-c-check">
                        <input
                            type="radio"
                            class="pf-c-check__input"
                            name="${prompt.fieldKey}"
                            id="${id}"
                            ?checked="${prompt.initialValue === choice.value}"
                            ?required="${prompt.required}"
                            value="${choice.value}"
                        />
                        <label class="pf-c-check__label" for=${id}>${choice.label}</label>
                    </div> `;
                })}`;
            case PromptTypeEnum.AkLocale: {
                return LocalePrompt({
                    activeLanguageTag: this.activeLanguageTag,
                    prompt,
                    fieldId,
                    debug: this.can(CapabilitiesEnum.CanDebug),
                });
            }
            default:
                return html`<p>invalid type '${prompt.type}'</p>`;
        }
    }

    protected renderPromptHelpText(prompt: StagePrompt): SlottedTemplateResult {
        if (!prompt.subText) {
            return null;
        }

        return html`<p class="pf-c-form__helper-text">${unsafeHTML(prompt.subText)}</p>`;
    }

    protected shouldRenderInWrapper(prompt: StagePrompt): boolean {
        // Special types that aren't rendered in a wrapper
        return !(
            prompt.type === PromptTypeEnum.Static ||
            prompt.type === PromptTypeEnum.Hidden ||
            prompt.type === PromptTypeEnum.Separator ||
            this.isAlertPromptType(prompt)
        );
    }

    protected renderField(prompt: StagePrompt): SlottedTemplateResult {
        // Checkbox is rendered differently
        if (prompt.type === PromptTypeEnum.Checkbox) {
            const requiredMark = prompt.required
                ? html`<span class="pf-c-check__label-required" aria-hidden="true">*</span>`
                : null;

            return html`<div class="pf-c-check">
                <input
                    type="checkbox"
                    class="pf-c-check__input"
                    id="${prompt.fieldKey}"
                    name="${prompt.fieldKey}"
                    ?checked=${prompt.initialValue !== ""}
                    ?required=${prompt.required}
                />
                <label class="pf-c-check__label" for="${prompt.fieldKey}">
                    ${prompt.label}${requiredMark}
                </label>
                ${
                    prompt.subText
                        ? html`<p class="pf-c-check__description">${unsafeHTML(prompt.subText)}</p>`
                        : null
                }
            </div>`;
        }

        if (this.shouldRenderInWrapper(prompt)) {
            const errors = this.challenge?.responseErrors?.[prompt.fieldKey];

            return html`<div class="pf-c-form__group">
                ${AKLabel(
                    {
                        required: prompt.required,
                        htmlFor: `field-${prompt.fieldKey}`,
                    },
                    prompt.label,
                )}
                ${this.renderPromptInner(prompt)} ${this.renderPromptHelpText(prompt)}
                ${AKFormErrors({ errors })}
            </div>`;
        }

        return html`${this.renderPromptInner(prompt)} ${this.renderPromptHelpText(prompt)}`;
    }

    protected renderContinue(): SlottedTemplateResult {
        return html`<fieldset class="ak-c-fieldset pf-c-form__group pf-m-action">
            <legend class="sr-only">${msg("Form actions")}</legend>
            <button name="continue" type="submit" class="pf-c-button pf-m-primary pf-m-block">
                ${msg("Continue")}
            </button>
        </fieldset>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<ak-flow-card .challenge=${this.challenge}>
            <form class="pf-c-form" @submit=${this.submitForm}>
                ${Array.from(this.challenge?.fields || [], (prompt) => {
                    return this.renderField(prompt);
                })}
                ${this.renderNonFieldErrors()} ${this.renderContinue()}
            </form>
        </ak-flow-card>`;
    }
}

export default PromptStage;

declare global {
    interface HTMLElementTagNameMap {
        "ak-stage-prompt": PromptStage;
    }
}
