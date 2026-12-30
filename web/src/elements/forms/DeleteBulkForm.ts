import "#elements/entities/UsedByTable";
import { isNamedEntity } from "#common/api/entities";
import { EVENT_REFRESH } from "#common/constants";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { MessageLevel } from "#common/messages";
import { plural } from "#common/ui/locale/plurals";

import { AKElement } from "#elements/Base";
import { type AKModal, renderDialog } from "#elements/dialogs";
import { BulkDeleteMetadata } from "#elements/entities/UsedByTable";
import { showMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";
import { onlyBinding } from "#elements/utils/properties";

import { UsedBy } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, PropertyValues, render } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { createRef, ref } from "lit/directives/ref.js";

/**
 * What confirming a {@linkcode DeleteBulkForm} does to the selected objects.
 */
export type BulkAction = "delete" | "remove" | "cancel";

/**
 * The wording a bulk action uses, given how many objects it covers and the singular and plural
 * names of their type.
 */
interface BulkActionMessages {
    heading(count: number, noun: string, nounPlural: string): string;
    confirmation(count: number, noun: string, nounPlural: string): string;
    success(count: number, noun: string, nounPlural: string): string;
    error(count: number, noun: string, nounPlural: string): string;
    submitLabel(count: number, noun: string, nounPlural: string): string;
}

const BulkActionMessageRecord: Record<BulkAction, BulkActionMessages> = {
    delete: {
        heading: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Delete ${formattedCount} ${noun}`, {
                        id: "bulk-action.delete.heading.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Delete ${formattedCount} ${nounPlural}`, {
                        id: "bulk-action.delete.heading.other",
                    }),
            }),
        confirmation: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Are you sure you want to delete ${formattedCount} ${noun}?`, {
                        id: "bulk-action.delete.confirmation.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Are you sure you want to delete ${formattedCount} ${nounPlural}?`, {
                        id: "bulk-action.delete.confirmation.other",
                    }),
            }),
        success: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Successfully deleted ${formattedCount} ${noun}.`, {
                        id: "bulk-action.delete.success.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Successfully deleted ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.delete.success.other",
                    }),
            }),
        error: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Failed to delete ${formattedCount} ${noun}.`, {
                        id: "bulk-action.delete.error.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Failed to delete ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.delete.error.other",
                    }),
            }),
        submitLabel: () => msg("Delete", { id: "bulk-action.delete.submit.label" }),
    },
    remove: {
        heading: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Remove ${formattedCount} ${noun}`, {
                        id: "bulk-action.remove.heading.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Remove ${formattedCount} ${nounPlural}`, {
                        id: "bulk-action.remove.heading.other",
                    }),
            }),
        confirmation: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Are you sure you want to remove ${formattedCount} ${noun}?`, {
                        id: "bulk-action.remove.confirmation.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Are you sure you want to remove ${formattedCount} ${nounPlural}?`, {
                        id: "bulk-action.remove.confirmation.other",
                    }),
            }),
        success: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Successfully removed ${formattedCount} ${noun}.`, {
                        id: "bulk-action.remove.success.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Successfully removed ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.remove.success.other",
                    }),
            }),
        error: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Failed to remove ${formattedCount} ${noun}.`, {
                        id: "bulk-action.remove.error.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Failed to remove ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.remove.error.other",
                    }),
            }),
        submitLabel: () => msg("Remove", { id: "bulk-action.remove.submit.label" }),
    },
    cancel: {
        heading: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Cancel ${formattedCount} ${noun}`, {
                        id: "bulk-action.cancel.heading.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Cancel ${formattedCount} ${nounPlural}`, {
                        id: "bulk-action.cancel.heading.other",
                    }),
            }),
        confirmation: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Are you sure you want to cancel ${formattedCount} ${noun}?`, {
                        id: "bulk-action.cancel.confirmation.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Are you sure you want to cancel ${formattedCount} ${nounPlural}?`, {
                        id: "bulk-action.cancel.confirmation.other",
                    }),
            }),
        success: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Successfully canceled ${formattedCount} ${noun}.`, {
                        id: "bulk-action.cancel.success.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Successfully canceled ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.cancel.success.other",
                    }),
            }),
        error: (count, noun, nounPlural) =>
            plural(count, {
                one: (formattedCount) =>
                    msg(str`Failed to cancel ${formattedCount} ${noun}.`, {
                        id: "bulk-action.cancel.error.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Failed to cancel ${formattedCount} ${nounPlural}.`, {
                        id: "bulk-action.cancel.error.other",
                    }),
            }),
        // A plain "Cancel" would read as dismissing the dialog, so the button repeats the heading.
        submitLabel: (count, noun, nounPlural) =>
            BulkActionMessageRecord.cancel.heading(count, noun, nounPlural),
    },
};

function defaultMetadata<T>(item: T): BulkDeleteMetadata[] {
    const rec = item as Record<string, unknown>;
    const meta: BulkDeleteMetadata[] = [];

    if (Object.hasOwn(rec, "name")) {
        meta.push({ key: msg("Name"), value: rec.name as string });
    }

    if (Object.hasOwn(rec, "pk")) {
        meta.push({ key: msg("ID"), value: rec.pk as string });
    }

    return meta;
}

/**
 * A confirmation dialog that applies one action, such as deleting, to every selected object.
 *
 * Its heading, confirmation prompt, and result messages come from {@linkcode action} and the
 * object type's names, pluralized for the number of objects.
 */
@customElement("ak-forms-delete-bulk")
export class DeleteBulkForm<T> extends AKElement {
    //#region Properties

    @property({ type: Boolean, useDefault: true })
    public open = false;

    @property(onlyBinding)
    public objects: T[] = [];

    @property({ type: String, useDefault: true })
    public action: BulkAction = "delete";

    /**
     * Singular name of the objects' type.
     *
     * Defaults to the `verboseName` of the table or other named element that renders this form.
     */
    @property({ type: String, attribute: "verbose-name", useDefault: true })
    public verboseName: string | null = null;

    /**
     * Plural name of the objects' type.
     *
     * Defaults to the `verboseNamePlural` of the table or other named element that renders this
     * form.
     */
    @property({ type: String, attribute: "verbose-name-plural", useDefault: true })
    public verboseNamePlural: string | null = null;

    /**
     * Replaces the confirmation prompt, for actions that need to name what the objects are
     * removed from.
     */
    @property({ type: String, attribute: "action-subtext", useDefault: true })
    public actionSubtext: string | null = null;

    @property(onlyBinding)
    public metadata: (item: T) => BulkDeleteMetadata[] = defaultMetadata;

    @property(onlyBinding)
    public usedBy?: (item: T) => Promise<UsedBy[]>;

    @property(onlyBinding)
    public delete?: (item: T) => Promise<unknown>;

    @state()
    protected submitting = false;

    #modalRef = createRef<AKModal>();
    #dialogAbortController: AbortController | null = null;

    /**
     * The message arguments shared by every string of the current action.
     */
    protected get messageArgs(): [count: number, noun: string, nounPlural: string] {
        const root = this.getRootNode();
        const host = root instanceof ShadowRoot && isNamedEntity(root.host) ? root.host : null;

        return [
            this.objects.length,
            this.verboseName ??
                host?.verboseName ??
                msg("Object", { id: "bulk-action.verbose-name.default.label" }),
            this.verboseNamePlural ??
                host?.verboseNamePlural ??
                msg("Objects", { id: "bulk-action.verbose-name-plural.default.label" }),
        ];
    }

    //#endregion

    //#region Event Listeners

    public show = (event?: Event): void => {
        event?.preventDefault();

        if (this.open) {
            return;
        }

        this.open = true;
    };

    public close = (): void => {
        if (!this.open && !this.#dialogAbortController) {
            return;
        }

        const modal = this.#modalRef.value;

        if (modal?.parentElement?.isConnected) {
            modal.close("close");

            return;
        }

        this.#dialogAbortController?.abort();
        this.#dialogAbortController = null;
        this.open = false;
    };

    protected cancelListener = (): void => {
        this.close();
    };

    protected confirmListener = (): Promise<void> => {
        return this.confirm();
    };

    //#endregion

    //#region Lifecycle

    public override disconnectedCallback(): void {
        this.#dialogAbortController?.abort();
        this.#dialogAbortController = null;

        super.disconnectedCallback();
    }

    protected override updated(changedProperties: PropertyValues<this>): void {
        super.updated(changedProperties);

        if (changedProperties.has("open")) {
            if (this.open) {
                this.#openDialog();
            } else {
                const modal = this.#modalRef.value;

                if (modal?.parentElement?.isConnected) {
                    modal.close("close");
                } else {
                    this.#dialogAbortController?.abort();
                    this.#dialogAbortController = null;
                }
            }

            return;
        }

        const dialog = this.#modalRef.value?.parentElement;

        if (this.open && dialog?.isConnected) {
            render(this.renderModal(), dialog);
        }
    }

    //#endregion

    //#region Actions

    #openDialog(): void {
        if (this.#dialogAbortController) {
            return;
        }

        const abortController = new AbortController();
        this.#dialogAbortController = abortController;

        renderDialog(this.renderModal(), {
            invokerElement: this,
            signal: abortController.signal,
            onDispose: () => {
                if (this.#dialogAbortController === abortController) {
                    this.#dialogAbortController = null;
                }

                this.open = false;
            },
        });
    }

    protected confirm(): Promise<void> {
        const deleteHandler = this.delete;

        if (this.submitting || !deleteHandler) {
            return Promise.resolve();
        }

        const messages = BulkActionMessageRecord[this.action];
        const args = this.messageArgs;

        this.submitting = true;

        return Promise.resolve()
            .then(() => Promise.all(this.objects.map((item) => deleteHandler(item))))
            .then(() => {
                showMessage({
                    message: messages.success(...args),
                    level: MessageLevel.success,
                });

                this.dispatchEvent(
                    new CustomEvent(EVENT_REFRESH, {
                        bubbles: true,
                        composed: true,
                    }),
                );

                this.close();
            })
            .catch((error: unknown) => {
                return parseAPIResponseError(error).then((parsedError) => {
                    showMessage({
                        message: messages.error(...args),
                        description: pluckErrorDetail(parsedError),
                        level: MessageLevel.error,
                    });
                });
            })
            .finally(() => {
                this.submitting = false;
            });
    }

    //#endregion

    //#region Render

    protected renderNotices(): HTMLElement[] {
        return Array.from(this.querySelectorAll<HTMLElement>('[slot="notice"]')).map((node) => {
            const clone = node.cloneNode(true) as HTMLElement;
            clone.removeAttribute("slot");

            return clone;
        });
    }

    protected renderModal(): SlottedTemplateResult {
        const messages = BulkActionMessageRecord[this.action];
        const args = this.messageArgs;

        return html`<ak-modal ${ref(this.#modalRef)} headline=${messages.heading(...args)}>
            <div class="pf-c-form pf-m-horizontal">
                <p class="pf-c-title">${this.actionSubtext ?? messages.confirmation(...args)}</p>
                ${this.renderNotices()}
            </div>
            <ak-used-by-table
                .items=${this.objects}
                .usedBy=${this.usedBy}
                .metadata=${this.metadata}
            >
            </ak-used-by-table>
            <button
                slot="actions"
                type="button"
                @click=${this.cancelListener}
                class="pf-c-button pf-m-plain"
            >
                ${msg("Cancel")}
            </button>
            <button
                slot="actions"
                type="button"
                ?disabled=${this.submitting || !this.delete}
                @click=${this.confirmListener}
                class="pf-c-button pf-m-danger"
            >
                ${messages.submitLabel(...args)}
            </button>
        </ak-modal>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<slot name="trigger" @click=${this.show}></slot>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-forms-delete-bulk": DeleteBulkForm<object>;
    }
}
