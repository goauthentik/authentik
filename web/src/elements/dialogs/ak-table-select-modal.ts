import { AKModal } from "#elements/dialogs/ak-modal";
import { isFormField } from "#elements/forms/form-associated-element";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";
import { onlyBinding } from "#elements/utils/properties";

import { msg } from "@lit/localize";
import { html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";
import { createRef, ref } from "lit/directives/ref.js";

export type TableSelectConfirmHandler<T = unknown> = {
    (items: T[]): void | Promise<void>;
};

type BivariantConfirmHandler<T> = {
    bivarianceHack(items: T[]): void | Promise<void>;
}["bivarianceHack"];

/**
 * A modal dialog that hosts a selectable table and invokes {@linkcode onConfirm}
 * with the table's selected items when confirmed.
 *
 * @template T The type of items returned by the hosted table's `toJSON()`.
 */
@customElement("ak-table-select-modal")
export class TableSelectModal<T = unknown> extends AKModal {
    //#region Properties

    @property({ type: String, attribute: "submit-label", useDefault: true })
    public submitLabel: string = msg("Confirm", { id: "table-select-modal.confirm" });

    @property({ type: String })
    public help: string | null = null;

    /**
     * Renders the selectable table element inside the modal body.
     */
    @property(onlyBinding)
    public renderTable?: () => SlottedTemplateResult;

    /**
     * Called with the selected items when the user confirms the selection.
     */
    @property(onlyBinding)
    public onConfirm?: BivariantConfirmHandler<T>;

    @state()
    protected submitting = false;

    #bodyRef = createRef<HTMLDivElement>();

    //#endregion

    //#region Event Listeners

    #confirmListener = (): Promise<void> => {
        if (this.submitting) {
            return Promise.resolve();
        }

        const table = Array.from(this.#bodyRef.value?.children ?? []).find(isFormField);
        const items = (table?.toJSON() as T[] | undefined) ?? [];

        this.submitting = true;

        return Promise.resolve()
            .then(() => this.onConfirm?.(items))
            .then(() => {
                this.close("confirm");
            })
            .catch((error: unknown) => {
                this.logger.error("Failed to confirm table selection", error);

                return showAPIErrorMessage(error);
            })
            .finally(() => {
                this.submitting = false;
            });
    };

    //#endregion

    //#region Lifecycle

    public override updated(changedProperties: PropertyValues<this>): void {
        super.updated(changedProperties);

        const table = Array.from(this.#bodyRef.value?.children ?? []).find(isFormField);

        if (table && "visible" in table && !table.visible) {
            table.visible = true;
        }
    }

    //#endregion

    //#region Render

    protected override renderActions(): SlottedTemplateResult {
        return html`<footer
            aria-label=${msg("Dialog actions", { id: "table-select-modal.actions.aria-label" })}
            class="ak-c-dialog__footer"
            part="actions"
        >
            <button @click=${this.closeListener} class="pf-c-button pf-m-link" type="button">
                ${this.cancelButtonLabel ?? msg("Cancel", { id: "table-select-modal.cancel" })}
            </button>
            <button
                @click=${this.#confirmListener}
                ?disabled=${this.submitting}
                class="pf-c-button pf-m-primary"
                type="button"
                part="submit-button"
            >
                ${this.submitLabel}
            </button>
        </footer>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<div
            ${ref(this.#bodyRef)}
            class="ak-c-dialog__body ak-m-thin-scrollbar ak-m-scroll-shadows"
            part="body"
            role="region"
            aria-label=${msg("Dialog content")}
        >
            ${this.help ? html`<p class="pf-c-form__helper-text">${this.help}</p>` : null}
            ${guard([this.renderTable], () => this.renderTable?.() ?? null)}
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-table-select-modal": TableSelectModal;
    }
}
