import "#elements/Spinner";
import { PFSize } from "#common/enums";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { AKRefreshEvent } from "#common/events";

import { AggregateCard } from "#elements/cards/AggregateCard";
import { listen } from "#elements/decorators/listen";
import { SlottedTemplateResult } from "#elements/types";

import { P4Disposition } from "#styles/patternfly/constants";

import { msg } from "@lit/localize";
import { html, PropertyValues } from "lit";
import { property } from "lit/decorators.js";

export interface AdminStatus {
    icon: string;
    message?: SlottedTemplateResult;
    tone: P4Disposition;
}

/**
 * Abstract base class for admin status cards with robust state management
 *
 * @template T - Type of the primary data value used in the card
 * @property {() => Promise<T>} getPrimaryValue - Replaces the card's fetch, e.g. to supply fixture
 *   data in stories.
 */
export abstract class AdminStatusCard<T> extends AggregateCard {
    // Neutral (gray) banner while loading, until the first status resolves
    public override tone: P4Disposition = P4Disposition.Neutral;

    /**
     * Current data value state
     */
    @property({ attribute: false })
    public value: T | null = null;

    /**
     * Current status state derived from value
     */
    @property({ attribute: false })
    public status: AdminStatus | null = null;

    /**
     * Current error, if any.
     */
    @property({ attribute: false })
    public error: APIError | null = null;

    /**
     * Fetch the primary value for the card.
     */
    protected abstract getPrimaryValue(): Promise<T>;

    /**
     * Get the status for the given value.
     *
     * @param value The primary value for which to determine status
     */
    protected abstract getStatus(value: T): Promise<AdminStatus>;

    protected override firstUpdated(changed: PropertyValues<this>): void {
        super.firstUpdated(changed);

        this.refresh();
    }

    /**
     * Fetch primary data and handle errors.
     */
    @listen(AKRefreshEvent)
    protected refresh(): Promise<void> {
        return this.getPrimaryValue()
            .then((value: T) => {
                this.value = value; // Triggers shouldUpdate
                this.error = null;
            })
            .catch(async (error: unknown) => {
                this.status = null;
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
    protected override shouldUpdate(changed: PropertyValues<this>): boolean {
        if (!changed.has("value") || this.value === null) {
            return true;
        }

        // When value changes, fetch new status
        this.getStatus(this.value)
            .then((status) => {
                this.status = status;
                this.tone = status.tone;
                this.error = null;
            })
            .catch(async (error: unknown) => {
                this.status = null;
                this.tone = P4Disposition.Warning;
                this.error = await parseAPIResponseError(error);
            });

        // Prevent immediate re-render if only value changed

        return changed.size > 1;
    }

    /**
     * Render the primary value display
     *
     * @returns TemplateResult displaying the value
     */
    protected renderValue(): SlottedTemplateResult {
        return this.value ?? null;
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
                <i class="${status.icon}" aria-hidden="true"></i>${this.renderValue()}
            </h2>
            ${
                status.message
                    ? html`<p class="subtext">${status.message}</p>`
                    : html`<p class="subtext" aria-hidden="true">&nbsp;</p>`
            }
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
                <i aria-hidden="true" class="fa fa-times"></i>${msg("Failed to fetch")}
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
                <ak-spinner size=${PFSize.Large}></ak-spinner>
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
    protected override renderInner(): SlottedTemplateResult {
        if (this.status) {
            return this.renderStatus(this.status);
        }

        if (this.error) {
            return this.renderError(pluckErrorDetail(this.error));
        }

        return this.renderLoading();
    }
}
