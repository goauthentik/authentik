import { PFSize } from "#common/enums";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { MessageLevel } from "#common/messages";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showAPIErrorMessage, showMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-forms-confirm")
export class ConfirmationForm extends AKModal {
    //#region Properties

    public override size: PFSize = PFSize.Small;

    @property({ type: String, attribute: "success-message" })
    public successMessage!: string;

    @property({ type: String, attribute: "error-message" })
    public errorMessage!: string;

    @property({ type: Boolean, attribute: "non-submittable", useDefault: true })
    public nonSubmittable = false;

    @property({ type: String })
    public action!: string;

    @property({ type: String, attribute: "action-level", useDefault: true })
    public actionLevel = "pf-m-danger";

    @property({ attribute: false })
    public body?: SlottedTemplateResult | (() => SlottedTemplateResult);

    @property({ attribute: false })
    public onConfirm!: () => Promise<unknown>;

    @property({ attribute: false })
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

    //#region Actions

    async #runOnOpen(): Promise<void> {
        try {
            await this.onOpen?.();

            if (this.isConnected) {
                this.requestUpdate();
            }
        } catch (error: unknown) {
            this.logger.error("Failed to open confirmation modal", error);

            await showAPIErrorMessage(error);
        }
    }

    public async confirm(): Promise<void> {
        if (this.submitting) {
            return;
        }

        this.submitting = true;

        try {
            await this.onConfirm();
            this.onSuccess();
            this.close("submitted");
        } catch (error: unknown) {
            await this.onError(error);
        } finally {
            this.submitting = false;
        }
    }

    public onSuccess(): void {
        showMessage({
            message: this.successMessage,
            level: MessageLevel.success,
        });
    }

    public async onError(error: unknown): Promise<void> {
        const parsedError = await parseAPIResponseError(error);

        showMessage({
            message: msg(str`${this.errorMessage}: ${pluckErrorDetail(parsedError)}`),
            level: MessageLevel.error,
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
                          ?disabled=${this.submitting}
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
