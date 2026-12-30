import "#elements/EmptyState";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFPage from "@patternfly/patternfly/components/Page/page.css";
import PFBase from "@patternfly/patternfly/patternfly-base.css";

import { AKElement } from "#elements/Base";
import { TransclusionParentSymbol } from "#elements/dialogs/shared";
import { renderDialog } from "#elements/dialogs/utils";
import { AKFormSubmittedEvent } from "#elements/forms/events";
import { Form } from "#elements/forms/Form";
import { registerNavigationGuard } from "#elements/router/core/guards";
import { navigate } from "#elements/router/core/navigation";
import { setPageDetails } from "#elements/router/meta";
import { SlottedTemplateResult } from "#elements/types";

import { msg } from "@lit/localize";
import { css, CSSResult, html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";

/**
 * Where to go once the form has been submitted, given the response it returned.
 */
export type SuccessDestination = string | ((response: unknown) => string);

/**
 * A page that hosts a form.
 *
 * The form is unchanged from the one a dialog would show: the page takes over its header and
 * actions ({@linkcode Form.chrome}), puts the header in the page navbar and the actions in a
 * footer, and turns "the dialog closed" into "the router navigated".
 *
 * Leaving a page is not the deliberate act that closing a dialog was — the back button, the
 * sidebar and a typed URL all do it — so a page with edits in it registers a navigation guard and
 * asks before discarding them.
 *
 * @example
 *     ```ts
 *     html`<ak-form-page
 *     page-title=${msg("New invitation")}
 *     cancel-href=${InvitationRoutes.list.href()}
 *     .successHref=${InvitationRoutes.list.href()}
 *     >
 *     <ak-invitation-form></ak-invitation-form>
 *     </ak-form-page>`;
 *     ```
 *
 * @slot - The form.
 */
@customElement("ak-form-page")
export class FormPage extends AKElement {
    public static styles: CSSResult[] = [
        PFBase,
        PFPage,
        PFCard,
        PFButton,
        css`
            .pf-c-card__footer {
                display: flex;
                align-items: center;
                gap: var(--pf-global--spacer--sm);
            }

            /* The form's actions come wrapped in a footer of their own; flatten that row. */
            .pf-c-card__footer [part="form-actions"] {
                display: contents;
            }
        `,
    ];

    public [TransclusionParentSymbol] = true;

    //#region Properties

    /**
     * The page's title, shown in the navbar and the document title.
     *
     * Falls back to the form's own headline.
     */
    @property({ type: String, attribute: "page-title" })
    public pageTitle: string | null = null;

    @property({ type: String, attribute: "page-description" })
    public pageDescription: string | null = null;

    @property({ type: String, attribute: "page-icon" })
    public pageIcon: string | null = null;

    /**
     * Where the cancel button goes. Without one, no cancel button is rendered.
     */
    @property({ type: String, attribute: "cancel-href" })
    public cancelHref: string | null = null;

    /**
     * Where to go once the form has been submitted.
     */
    @property({ attribute: false })
    public successHref?: SuccessDestination;

    /**
     * Set by the form's `verboseName` setter when it resolves, so the page can re-read a header
     * that was not known at first paint.
     */
    @property({ attribute: false })
    public slottedElementUpdatedAt: Date | null = null;

    //#endregion

    //#region State

    @state()
    protected form: Form | null = null;

    /**
     * Whether the form has been edited since it was loaded or last submitted.
     */
    @state()
    protected dirty = false;

    #disposeGuard: (() => void) | null = null;

    //#endregion

    //#region Lifecycle

    public override connectedCallback(): void {
        super.connectedCallback();

        this.addEventListener("input", this.#inputListener);
        this.addEventListener(AKFormSubmittedEvent.eventName, this.#submittedListener);
    }

    public override disconnectedCallback(): void {
        this.removeEventListener("input", this.#inputListener);
        this.removeEventListener(AKFormSubmittedEvent.eventName, this.#submittedListener);

        this.#releaseGuard();

        super.disconnectedCallback();
    }

    protected override updated(changedProperties: PropertyValues<this>): void {
        super.updated(changedProperties);

        this.#adoptForm();
        this.#publishPageDetails();
    }

    //#endregion

    //#region Form adoption

    /**
     * Claim the slotted form, taking over its header and actions.
     */
    #adoptForm(): void {
        const slot = this.renderRoot.querySelector("slot");

        const next =
            slot
                ?.assignedElements({ flatten: true })
                .find((element): element is Form => element instanceof Form) ?? null;

        if (!next || next === this.form) return;

        next.chrome = "host";

        this.form = next;
    }

    #publishPageDetails(): void {
        const header = this.pageTitle || this.form?.headline || this.form?.verboseName || null;

        setPageDetails({
            header,
            description: this.pageDescription,
            icon: this.pageIcon,
        });
    }

    //#endregion

    //#region Unsaved work

    #inputListener = (): void => {
        if (this.dirty) return;

        this.dirty = true;

        // Armed in the same task as the edit: a navigation can follow it immediately, and a
        // guard that waited for the next render would miss it.
        this.#syncGuard();
    };

    #submittedListener = (event: Event): void => {
        // The form's own work is done; the page decides where that leaves the user.
        this.dirty = false;
        this.#releaseGuard();

        const { successHref } = this;

        if (!successHref) return;

        const response = (event as AKFormSubmittedEvent).response;
        const destination = typeof successHref === "function" ? successHref(response) : successHref;

        navigate(destination, { force: true });
    };

    #syncGuard(): void {
        if (!this.dirty) {
            this.#releaseGuard();

            return;
        }

        this.#disposeGuard ??= registerNavigationGuard(this.#guard);
    }

    #releaseGuard(): void {
        this.#disposeGuard?.();
        this.#disposeGuard = null;
    }

    /**
     * Refuse the navigation and ask, rather than discarding edits silently. Answering "discard"
     * drops the guard and repeats the navigation.
     */
    #guard = (destination: URL): boolean => {
        if (!this.dirty) return true;

        if (this.#asking) return false;

        this.#asking = true;

        this.#confirmDiscard().then((discard) => {
            this.#asking = false;

            if (!discard) return;

            this.dirty = false;
            this.#releaseGuard();

            navigate(destination, { force: true });
        });

        return false;
    };

    #asking = false;

    #confirmDiscard(): Promise<boolean> {
        const { promise, resolve } = Promise.withResolvers<boolean>();

        const decide = (discard: boolean) => (event: Event) => {
            resolve(discard);

            (event.target as HTMLElement).closest("dialog")?.close();
        };

        renderDialog(
            html`<ak-modal
                headline=${msg("Discard unsaved changes?", {
                    id: "form-page.discard.headline",
                })}
            >
                <p>
                    ${msg("This form has changes that have not been saved.", {
                        id: "form-page.discard.description",
                    })}
                </p>
                <button
                    slot="actions"
                    type="button"
                    class="pf-c-button pf-m-danger"
                    @click=${decide(true)}
                >
                    ${msg("Discard", { id: "form-page.discard.confirm" })}
                </button>
                <button
                    slot="actions"
                    type="button"
                    class="pf-c-button pf-m-link"
                    @click=${decide(false)}
                >
                    ${msg("Keep editing", { id: "form-page.discard.cancel" })}
                </button>
            </ak-modal>`,
            // Dismissing the dialog any other way means "keep editing".
            { onDispose: () => resolve(false) },
        );

        return promise;
    }

    //#endregion

    //#region Rendering

    protected renderActions(): SlottedTemplateResult {
        const { form, cancelHref } = this;

        return html`<footer class="pf-c-card__footer" part="actions">
            ${form?.renderActions(true) ?? null}
            ${
                cancelHref
                    ? html`<a class="pf-c-button pf-m-link" href=${cancelHref}>
                          ${msg("Cancel", { id: "form-page.cancel" })}
                      </a>`
                    : null
            }
        </footer>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<section class="pf-c-page__main-section pf-m-light">
            <div class="pf-c-card">
                <div class="pf-c-card__body">
                    <slot @slotchange=${() => this.#adoptForm()}></slot>
                </div>
                ${this.renderActions()}
            </div>
        </section>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-form-page": FormPage;
    }
}
