import "#elements/ak-i";
import "#elements/Spinner";
import { EVENT_REFRESH } from "#common/constants";
import { PFSize } from "#common/enums";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";

import { AggregateCard } from "#elements/cards/AggregateCard";
import { SlottedTemplateResult } from "#elements/types";

import { P4Disposition } from "#styles/patternfly/constants";

import { ifDefined } from "lit-html/directives/if-defined.js";
import { match, P } from "ts-pattern";

import { msg } from "@lit/localize";
import { html, nothing, PropertyValues } from "lit";
import { state } from "lit/decorators.js";

export interface AdminStatus {
    icon: string;
    message?: SlottedTemplateResult;
    tone: P4Disposition;
}

/**
 * Abstract base class for admin status cards with robust state management
 *
 * @template T - Type of the primary data value used in the card
 */
export abstract class AdminStatusCard<T> extends AggregateCard {
    // Neutral (gray) banner while loading, until the first status resolves
    public override tone: P4Disposition = P4Disposition.Neutral;

    // Current data value state
    @state()
    value?: T;

    // Current status state derived from value
    @state()
    protected status?: AdminStatus;

    // Current error state if any request fails
    @state()
    protected error?: APIError;

    // Abstract methods to be implemented by subclasses
    abstract getPrimaryValue(): Promise<T>;
    abstract getStatus(value: T): Promise<AdminStatus>;

    constructor() {
        super();
        // Proper binding for event handler
        this.fetchData = this.fetchData.bind(this);
        // Register refresh event listener
        this.addEventListener(EVENT_REFRESH, this.fetchData);
    }

    // Lifecycle method: Called when component is added to DOM
    connectedCallback(): void {
        super.connectedCallback();
        // Initial data fetch
        this.fetchData();
    }

    /**
     * Fetch primary data and handle errors
     */
    private fetchData() {
        this.getPrimaryValue()
            .then((value: T) => {
                this.value = value; // Triggers shouldUpdate
                this.error = undefined;
            })
            .catch(async (error: unknown) => {
                this.status = undefined;
                this.tone = P4Disposition.Neutral;
                this.error = await parseAPIResponseError(error);
            });
    }

    /**
     * Lit lifecycle method: Determine if component should update
     *
     * @param changed - Map of changed properties
     *
     * @returns Boolean indicating if update should proceed
     */
    shouldUpdate(changed: PropertyValues<this>) {
        if (changed.has("value") && this.value !== undefined) {
            // When value changes, fetch new status
            this.getStatus(this.value)
                .then((status) => {
                    this.status = status;
                    this.tone = status.tone;
                    this.error = undefined;
                })
                .catch(async (error: unknown) => {
                    this.status = undefined;
                    this.tone = P4Disposition.Warning;
                    this.error = await parseAPIResponseError(error);
                });

            // Prevent immediate re-render if only value changed
            if (changed.size === 1) return false;
        }

        return true;
    }

    /**
     * Render the primary value display
     *
     * @returns TemplateResult displaying the value
     */
    protected renderValue(): SlottedTemplateResult {
        return this.value ? html`${this.value}` : nothing;
    }

    /**
     * Decide if a color needs to be applied
     */
    protected getVariant(status: string) {
        return (
            match(status.replace("status.", ""))
                .with(P.union("success", "warning", "info", "danger"), (a) => a)
                .with("failure", () => "danger")
                .otherwise(() => null) ?? undefined
        );
    }

    /**
     * Render status state
     *
     * @param status - AdminStatus object containing icon and message
     *
     * @returns TemplateResult for status display
     */
    private renderStatus(status: AdminStatus): SlottedTemplateResult {
        return html`<div class="status-container">
            <h2 class="status-heading">
                <ak-i
                    icon="${status.icon}"
                    variant=${ifDefined(this.getVariant(status.icon))}
                    aria-hidden="true"
                ></ak-i
                >${this.renderValue()}
            </h2>
            ${status.message ? html`<p class="subtext">${status.message}</p>` : nothing}
        </div>`;
    }

    /**
     * Render error state
     *
     * @param error - Error message to display
     *
     * @returns TemplateResult for error display
     */
    private renderError(error: string): SlottedTemplateResult {
        return html`<div class="status-container">
            <h2 class="status-heading" role="alert" aria-live="assertive">
                <ak-i icon="outcome.failed" aria-hidden="true"></ak-i>${msg("Failed to fetch")}
            </h2>
            <p class="subtext">${error}</p>
        </div>`;
    }

    /**
     * Render loading state
     *
     * @returns TemplateResult for loading spinner
     */
    private renderLoading(): SlottedTemplateResult {
        return html`<div class="status-container">
            <h2 class="status-heading">
                <ak-spinner size="${PFSize.Large}"></ak-spinner>
            </h2>
            <!-- Reserve the status message's line so the card doesn't grow once loaded -->
            <p class="subtext" aria-hidden="true">&nbsp;</p>
        </div> `;
    }

    /**
     * Main render method that selects appropriate state display
     *
     * @returns TemplateResult for current component state
     */
    renderInner(): SlottedTemplateResult {
        return this.status
            ? this.renderStatus(this.status) // Status available
            : this.error
              ? this.renderError(pluckErrorDetail(this.error)) // Error state
              : this.renderLoading(); // Loading state
    }
}
