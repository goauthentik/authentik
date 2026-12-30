import "#elements/EmptyState";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFWizard from "@patternfly/patternfly/components/Wizard/wizard.css";
import PFBase from "@patternfly/patternfly/patternfly-base.css";

import { AKElement } from "#elements/Base";
import { navigate, RouterNavigateEvent } from "#elements/router/core/navigation";
import { joinPath } from "#elements/router/core/paths";
import { setPageDetails } from "#elements/router/meta";
import { routedTabBaseContext } from "#elements/tabs/tab-context";
import { SlottedTemplateResult } from "#elements/types";
import {
    type ResolvedPhase,
    type Wizard,
    type WizardStepDefinition,
} from "#elements/wizard/define";

import { consume } from "@lit/context";
import { msg } from "@lit/localize";
import { css, CSSResult, html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";

/**
 * A wizard as a page, with a step per URL.
 *
 * @remarks
 *   Named `RoutedWizardPage` only to stay clear of the legacy slot-driven {@linkcode WizardPage},
 *   which it is meant to replace. Rename it once that one is gone. The rail shows every phase from
 *   the first paint, whether or not its steps are known yet, so the journey does not grow under the
 *   user as they answer. Moving between steps is a real navigation, so the back button, a reload
 *   and a shared link all land where they should — {@linkcode Wizard.landOn} walks a URL back to the
 *   first unanswered step rather than trusting it. The mount path comes from the outlet, through
 *   the same context routed tabs use, so a wizard route needs no wiring beyond rendering this
 *   element.
 */
@customElement("ak-routed-wizard")
export class RoutedWizardPage<S = unknown> extends AKElement {
    public static styles: CSSResult[] = [
        PFBase,
        PFButton,
        PFWizard,
        css`
            :host {
                display: block;
            }

            /* The component is written for a dialog; on a page it takes the height it needs. */
            .pf-c-wizard {
                height: auto;
            }

            /* Without this, a wide step body (the type grid) overflows its flex track. */
            .pf-c-wizard__main,
            .pf-c-wizard__main-body {
                min-width: 0;
            }

            .pf-c-wizard__main {
                overflow: auto;
            }

            .pf-c-wizard__nav-link[aria-disabled="true"] {
                cursor: default;
                opacity: 0.6;
            }

            .pf-c-wizard__footer {
                gap: var(--pf-global--spacer--sm);
            }
        `,
    ];

    //#region Properties

    @property({ attribute: false })
    public wizard?: Wizard<S>;

    @property({ type: String, attribute: "page-title" })
    public pageTitle: string | null = null;

    @property({ type: String, attribute: "page-icon" })
    public pageIcon: string | null = null;

    /**
     * Where the cancel button goes.
     */
    @property({ type: String, attribute: "cancel-href" })
    public cancelHref: string | null = null;

    /**
     * Called when the last step is finished.
     */
    @property({ attribute: false })
    public submit?: (state: S) => Promise<void>;

    @property({ type: String, attribute: "submit-label" })
    public submitLabel: string | null = null;

    /**
     * Called whenever the state changes, including once it has been read from the URL.
     *
     * For the page that owns whatever the wizard's steps cannot load themselves — a type list, a
     * lazily imported form — to react to an answer.
     */
    @property({ attribute: false })
    public onState?: (state: S) => void | Promise<void>;

    /**
     * The absolute path this wizard is mounted at, published by the outlet.
     */
    @consume({ context: routedTabBaseContext, subscribe: true })
    public mountPath = "";

    //#endregion

    //#region State

    @state()
    private wizardState: S | null = null;

    @state()
    private activeStepId: string | null = null;

    @state()
    private submitting = false;

    /**
     * The state is read out of the URL once. Later navigations move between steps; re-reading
     * would discard everything typed since, which the URL deliberately does not carry.
     */
    #hydrated = false;

    /**
     * Set once this wizard has been navigated away from, after which it writes no more URLs.
     */
    #stale = false;

    //#endregion

    //#region Lifecycle

    public override connectedCallback(): void {
        super.connectedCallback();

        window.addEventListener("popstate", this.#onLocationChange);
        window.addEventListener(RouterNavigateEvent.eventName, this.#onLocationChange);

        this.#sync();
    }

    public override disconnectedCallback(): void {
        window.removeEventListener("popstate", this.#onLocationChange);
        window.removeEventListener(RouterNavigateEvent.eventName, this.#onLocationChange);

        super.disconnectedCallback();
    }

    protected override willUpdate(changedProperties: PropertyValues<this>): void {
        if (changedProperties.has("mountPath") && this.#hydrated) {
            // The outlet has moved on to another page and is still handing this one context on
            // its way out. Projecting the wizard's steps onto the new page's URL would undo the
            // navigation that replaced it.
            this.#stale = true;

            return;
        }

        if (changedProperties.has("wizard") || changedProperties.has("mountPath")) {
            this.#hydrated = false;

            this.#sync();
        }
    }

    protected override updated(): void {
        if (!this.pageTitle) return;

        setPageDetails({ header: this.pageTitle, icon: this.pageIcon });
    }

    //#endregion

    /**
     * Find an element the active step rendered.
     *
     * A step's body lives in this host's shadow root, so a page that has to reach the element it
     * declared — to submit the form on the last step, say — asks here rather than guessing at the
     * tree.
     */
    public queryStep<T extends Element = Element>(selector: string): T | null {
        return this.renderRoot.querySelector<T>(selector);
    }

    //#region Location

    #onLocationChange = (): void => this.#sync();

    /**
     * The path segments after the wizard's mount point.
     */
    #tail(): string[] {
        const { pathname } = window.location;
        const base = this.mountPath;

        const rest = base && pathname.startsWith(base) ? pathname.slice(base.length) : "";

        return rest.split("/").filter(Boolean);
    }

    #sync(): void {
        const { wizard } = this;

        if (!wizard || !this.isConnected || this.#stale) return;

        // A submit navigates away on success; the wizard stops steering the URL at that point.
        if (this.submitting) return;

        const segments = this.#tail();
        const search = Object.fromEntries(new URLSearchParams(window.location.search));

        if (!this.#hydrated) {
            const { state, requested } = wizard.parse(segments, search);

            this.wizardState = state;
            this.#hydrated = true;
            this.#land(requested);

            void this.onState?.(state);

            return;
        }

        const last = segments.at(-1) ?? null;

        this.#land(last);
    }

    /**
     * Put the wizard on the step the state justifies, correcting the URL when it asked for
     * another one.
     */
    #land(requested: string | null): void {
        const { wizard, wizardState } = this;

        if (!wizard || wizardState === null) return;

        const landed = wizard.landOn(wizardState, requested);

        this.activeStepId = landed?.id ?? null;

        if (landed && landed.id !== requested) {
            navigate(this.#href(landed.id), { mode: "replace" });
        }
    }

    #href(stepId: string): string {
        const { wizard, wizardState } = this;

        if (!wizard || wizardState === null) return this.mountPath;

        const { segments, search } = wizard.locate(wizardState, stepId);
        const query = new URLSearchParams(search).toString();

        return `${joinPath(this.mountPath, segments.join("/"))}${query ? `?${query}` : ""}`;
    }

    #goTo(stepId: string): void {
        navigate(this.#href(stepId));
    }

    //#endregion

    //#region Step interaction

    /**
     * Merge a change into the wizard's state.
     *
     * Public so the page hosting the wizard can supply what it loaded; steps use the `update`
     * their render context carries, which lands here.
     */
    public patch(change: Partial<S>): void {
        if (this.wizardState === null) return;

        const state = { ...this.wizardState, ...change };

        this.wizardState = state;

        // A change can open a later phase or close one, so where the wizard stands is re-read
        // rather than assumed, and the URL follows both the answer and the step.
        const landed = this.wizard?.landOn(state, this.activeStepId) ?? null;

        this.activeStepId = landed?.id ?? null;

        if (this.activeStepId) {
            navigate(this.#href(this.activeStepId), { mode: "replace" });
        }

        void this.onState?.(state);
    }

    #update = (change: Partial<S>): void => this.patch(change);

    #onNext = (): void => {
        const { wizard, wizardState, activeStepId } = this;

        if (!wizard || wizardState === null || !activeStepId) return;

        const next = wizard.next(wizardState, activeStepId);

        if (next) {
            this.#goTo(next.id);

            return;
        }

        this.#onSubmit();
    };

    #onBack = (): void => {
        const { wizard, wizardState, activeStepId } = this;

        if (!wizard || wizardState === null || !activeStepId) return;

        const previous = wizard.previous(wizardState, activeStepId);

        if (previous) this.#goTo(previous.id);
    };

    #onSubmit(): void {
        const { submit, wizardState } = this;

        if (!submit || wizardState === null || this.submitting) return;

        this.submitting = true;

        // Not marked stale here: a submit that fails validation leaves the user on the step,
        // and the wizard has to keep steering the URL. The outlet handing over another mount
        // path is the signal that it actually went somewhere.
        submit(wizardState).finally(() => {
            this.submitting = false;
        });
    }

    //#endregion

    //#region Rendering

    protected renderNavStep(step: WizardStepDefinition<S>, state: S): SlottedTemplateResult {
        const current = step.id === this.activeStepId;
        const reachable = this.wizard?.landOn(state, step.id)?.id === step.id;

        return html`<li class="pf-c-wizard__nav-item">
            <a
                class="pf-c-wizard__nav-link ${classMap({ "pf-m-current": current })}"
                href=${this.#href(step.id)}
                aria-current=${current ? "step" : nothing}
                aria-disabled=${reachable ? nothing : "true"}
                @click=${(event: Event) => {
                    if (reachable) return;

                    // An unreachable step would bounce back; say nothing happened instead.
                    event.preventDefault();
                }}
                >${step.label(state)}</a
            >
        </li>`;
    }

    protected renderNavPhase(phase: ResolvedPhase<S>, state: S): SlottedTemplateResult {
        if (phase.pending) {
            return html`<li class="pf-c-wizard__nav-item">
                <span class="pf-c-wizard__nav-link" aria-disabled="true">${phase.label}</span>
            </li>`;
        }

        // A phase of one step is that step; two or more get a heading with the steps beneath.
        if (phase.steps.length === 1) {
            return this.renderNavStep(phase.steps[0], state);
        }

        return html`<li class="pf-c-wizard__nav-item">
            <span class="pf-c-wizard__nav-link">${phase.label}</span>
            <ol class="pf-c-wizard__nav-list">
                ${phase.steps.map((step) => this.renderNavStep(step, state))}
            </ol>
        </li>`;
    }

    protected renderFooter(state: S): SlottedTemplateResult {
        const { wizard, activeStepId } = this;

        if (!wizard || !activeStepId) return nothing;

        const step = wizard.step(state, activeStepId);
        const next = wizard.next(state, activeStepId);
        const previous = wizard.previous(state, activeStepId);

        const complete = step?.complete?.(state) ?? true;

        // A phase that has not expanded yet still lies ahead, so the button says so rather than
        // offering to finish a wizard whose later steps are merely unknown.
        const phases = wizard.resolve(state);

        const phaseIndex = phases.findIndex((phase) =>
            phase.steps.some((candidate) => candidate.id === activeStepId),
        );

        const moreAhead = !!next || (phaseIndex !== -1 && phaseIndex < phases.length - 1);

        return html`<nav
            class="pf-c-wizard__footer"
            aria-label=${msg("Wizard navigation", { id: "wizard.footer.aria-label" })}
        >
            <button
                class="pf-c-button pf-m-primary"
                type="button"
                ?disabled=${!complete || this.submitting}
                @click=${this.#onNext}
            >
                ${
                    moreAhead
                        ? msg("Next", { id: "wizard.next" })
                        : (this.submitLabel ?? msg("Finish", { id: "wizard.finish" }))
                }
            </button>
            ${
                previous
                    ? html`<button
                          class="pf-c-button pf-m-secondary"
                          type="button"
                          @click=${this.#onBack}
                      >
                          ${msg("Back", { id: "wizard.back" })}
                      </button>`
                    : nothing
            }
            ${
                this.cancelHref
                    ? html`<a class="pf-c-button pf-m-link" href=${this.cancelHref}>
                          ${msg("Cancel", { id: "wizard.cancel" })}
                      </a>`
                    : nothing
            }
        </nav>`;
    }

    protected override render(): SlottedTemplateResult {
        const { wizard, wizardState: state, activeStepId } = this;

        if (!wizard || state === null) {
            return html`<ak-empty-state loading full-height></ak-empty-state>`;
        }

        const step = activeStepId ? wizard.step(state, activeStepId) : null;

        return html`<div class="pf-c-wizard">
            <div role="presentation" class="pf-c-wizard__outer-wrap">
                <div class="pf-c-wizard__inner-wrap">
                    <nav
                        class="pf-c-wizard__nav"
                        aria-label=${msg("Wizard steps", { id: "wizard.nav.aria-label" })}
                    >
                        <ol role="presentation" class="pf-c-wizard__nav-list">
                            ${wizard
                                .resolve(state)
                                .map((phase) => this.renderNavPhase(phase, state))}
                        </ol>
                    </nav>
                    <main role="presentation" class="pf-c-wizard__main">
                        <div role="presentation" class="pf-c-wizard__main-body">
                            ${step ? step.render({ state, update: this.#update }) : nothing}
                        </div>
                    </main>
                </div>
                ${this.renderFooter(state)}
            </div>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-routed-wizard": RoutedWizardPage;
    }
}
