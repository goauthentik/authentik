import "#elements/buttons/SpinnerButton/index";
import { PFSize } from "#common/enums";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { MessageLevel } from "#common/messages";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";

import { msg, str } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";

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

    //#endregion

    //#region Event Listeners

    protected cancelListener = async (): Promise<void> => {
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
            Promise.resolve(this.onOpen()).then(() => {
                if (this.isConnected) {
                    this.requestUpdate();
                }
            });
        }
    }

    //#endregion

    //#region Actions

    public confirm(): Promise<void> {
        return this.onConfirm()
            .then(() => {
                this.onSuccess();
                this.close("submitted");
            })
            .catch(async (error: unknown) => {
                await this.onError(error);
                throw error;
            });
    }

    public onSuccess(): void {
        showMessage({
            message: this.successMessage,
            level: MessageLevel.success,
        });
    }

    public onError(error: unknown): Promise<void> {
        return parseAPIResponseError(error).then((parsedError) => {
            showMessage({
                message: msg(str`${this.errorMessage}: ${pluckErrorDetail(parsedError)}`),
                level: MessageLevel.error,
            });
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
            <ak-spinner-button .callAction=${this.cancelListener} class="pf-m-plain">
                ${msg("Cancel")}
            </ak-spinner-button>
            ${
                this.nonSubmittable
                    ? nothing
                    : html`<ak-spinner-button
                          .callAction=${this.confirmListener}
                          class=${this.actionLevel}
                          >${this.action}</ak-spinner-button
                      >`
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
            <div class="pf-c-form pf-m-horizontal pf-c-content">${content ?? nothing}</div>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-forms-confirm": ConfirmationForm;
    }
}
