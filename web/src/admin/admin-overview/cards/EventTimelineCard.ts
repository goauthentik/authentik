import "#elements/EmptyState";
import "#elements/Tabs";
import "#elements/buttons/Dropdown";
import "#elements/buttons/ModalButton";
import "#elements/buttons/SpinnerButton/index";
import "#admin/components/ak-event-timeline";
import { aki } from "#common/api/client";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { EventWithContext } from "#common/events";

import { AggregateCard } from "#elements/cards/AggregateCard";
import { SlottedTemplateResult } from "#elements/types";

import { PAGE_SIZE } from "#admin/components/EventHistory/EventHistory.component";

import { EventsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { css, html } from "lit";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-event-timeline-card")
export class EventTimelineCard extends AggregateCard {
    static readonly styles = [
        ...AggregateCard.styles,
        css`
            [part="card-body"] {
                overflow-y: auto;
            }
        `,
    ];

    @state()
    protected events: EventWithContext[] | null = null;

    @state()
    protected error: APIError | null = null;

    public override icon = "pf-icon pf-icon-catalog";

    public override ariaLabel = msg("Recent events");

    public override label = msg("Last 50 Events");

    public override connectedCallback() {
        super.connectedCallback();

        this.#fetch().then((r) => {
            this.events = r;
        });
    }

    /**
     * Fetch a page of the event log.
     *
     * @returns `null` if the request failed; the reason is then in `error`.
     */
    async #fetch(page: number = 1) {
        try {
            const { results } = await aki(EventsApi).eventsEventsList({
                ordering: "-created",
                page,
                pageSize: PAGE_SIZE,
            });

            this.error = null;

            return results as EventWithContext[];
        } catch (error) {
            this.error = await parseAPIResponseError(error);

            return null;
        }
    }

    protected override renderInner(): SlottedTemplateResult {
        if (this.error) {
            return html`<ak-empty-state icon="fa-ban"
                ><span>${msg("Failed to fetch objects.")}</span>
                <div slot="body">${pluckErrorDetail(this.error)}</div>
            </ak-empty-state>`;
        }

        if (!this.events) {
            return html`<ak-empty-state default-label></ak-empty-state>`;
        }

        return html`<ak-event-timeline
            compact
            narrow
            no-expansion
            .events=${this.events}
        ></ak-event-timeline>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-event-timeline-card": EventTimelineCard;
    }
}
