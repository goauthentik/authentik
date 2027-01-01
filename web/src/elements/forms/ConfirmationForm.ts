import { PFSize } from "#common/enums";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { APIMessage, MessageLevel } from "#common/messages";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showAPIErrorMessage, showMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";
import { onlyBinding } from "#elements/utils/properties";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-forms-confirm")
export class ConfirmationForm extends AKModal {
    //#region Properties

    public override size: PFSize = PFSize.Small;

    @property({ type: String, attribute: "success-message", useDefault: true })
    public successMessage: string | null = null;

    @property({ type: String, attribute: "error-message", useDefault: true })
    public errorMessage: string | null = null;

    @property({ type: Boolean, attribute: "non-submittable", useDefault: true })
    public nonSubmittable = false;

    @property({ type: String, useDefault: true })
    public action: string = msg("Confirm", { id: "common.actions.confirm" });

    @property({ type: String, attribute: "action-level", useDefault: true })
    public actionLevel = "pf-m-danger";

    @property(onlyBinding)
    public body?: SlottedTemplateResult | (() => SlottedTemplateResult);

    @property(onlyBinding)
    public onConfirm?: () => Promise<unknown>;

    @property(onlyBinding)
    public onOpen?: () => void | Promise<void>;

    @state()
    protected submitting = false;

    //#endregion

    //#region Event Listeners

    protected cancelListener = (): void => {
        this.close("close");
    };

    protected confirmListener = (): Promise<void> => {
        return this.confirm();
    };

    //#endregion

    //#region Lifecycle

    public override connectedCallback(): void {
        super.connectedCallback();

        if (this.onOpen) {
            void this.#runOnOpen();
        }
    }

    //#endregion

    //#region Formatters

    protected formatAPISuccessMessage(): APIMessage | null {
        if (!this.successMessage) {
            return null;
        }

        return {
            level: MessageLevel.success,
            message: this.successMessage,
        };
    }

    protected formatAPIErrorMessage(error: APIError): APIMessage {
        const detail = pluckErrorDetail(error);

        if (this.errorMessage) {
            return {
                level: MessageLevel.error,
                message: this.errorMessage,
                description: detail,
            };
        }

        return {
            level: MessageLevel.error,
            message: detail,
        };
    }

    //#endregion

    //#region Actions

    #runOnOpen(): Promise<void> {
        return Promise.resolve()
            .then(() => this.onOpen?.())
            .then(() => {
                if (this.isConnected) {
                    this.requestUpdate();
                }
            })
            .catch((error: unknown) => {
                this.logger.error("Failed to open confirmation modal", error);

                return showAPIErrorMessage(error);
            });
    }

    public confirm(): Promise<void> {
        const confirmHandler = this.onConfirm;

        if (this.submitting || !confirmHandler) {
            return Promise.resolve();
        }

        this.submitting = true;

        return Promise.resolve()
            .then(() => confirmHandler())
            .then(() => {
                const successMessage = this.formatAPISuccessMessage();

                if (successMessage) {
                    showMessage(successMessage);
                }

                this.close("submitted");
            })
            .catch((error: unknown) => {
                return parseAPIResponseError(error).then((parsedError) => {
                    showMessage(this.formatAPIErrorMessage(parsedError));
                });
            })
            .finally(() => {
                this.submitting = false;
            });
    }

    //#endregion

    //#region Render

    protected override renderActions(): SlottedTemplateResult {
        return html`<footer
            aria-label=${msg("Form actions")}
            class="ak-c-dialog__footer"
            part="actions"
        >
            <button @click=${this.cancelListener} class="pf-c-button pf-m-plain" type="button">
                ${msg("Cancel")}
            </button>
            ${
                this.nonSubmittable
                    ? null
                    : html`<button
                          @click=${this.confirmListener}
                          ?disabled=${this.submitting || !this.onConfirm}
                          class="pf-c-button ${this.actionLevel}"
                          type="button"
                      >
                          ${this.action}
                      </button>`
            }
        </footer>`;
    }

    protected override render(): SlottedTemplateResult {
        const content = typeof this.body === "function" ? this.body() : this.body;

        return html`<div
            class="ak-c-dialog__body ak-m-thin-scrollbar ak-m-scroll-shadows"
            part="body"
            role="region"
            aria-label=${msg("Dialog content")}
        >
            <div class="pf-c-form pf-m-horizontal pf-c-content">${content ?? null}</div>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-forms-confirm": ConfirmationForm;
    }
}
