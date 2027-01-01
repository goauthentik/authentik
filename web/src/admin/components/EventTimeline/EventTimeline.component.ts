/**
 * @file Implementation code for the EventTimeline component
 */

import "#admin/components/ak-event-info";
import "#elements/ak-expansion-toggle";
import "#elements/cards/SectionCard";
import "#elements/EmptyState";
import Styles from "./EventTimeline.styles";
import { actionSeverity, targetName } from "./helpers";

import type { EventWithContext } from "#common/events";
import { actionToLabel } from "#common/labels";

import { toAdminInterface } from "#elements/router/core/interfaces";
import type { SlottedTemplateResult } from "#elements/types";

import { renderEventUser } from "#admin/events/utils";

import { msg, str } from "@lit/localize";
import { html, nothing, LitElement } from "lit";
import { property, state } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";

type DaysEvents = [Date, EventWithContext[]];

/**
 * Event Timeline
 *
 * Renders a list of events as an outline, grouped by day in the viewer's time zone. It never
 * fetches the list itself; see `ak-event-history` for that.
 *
 * Set the events to display with the `events` property; it has no attribute. They are shown in the
 * order given, which should be chronological.
 *
 * @element ak-event-timeline
 *
 * @attr compact - Halves the space between events
 * @attr narrow - Wraps each summary beneath its time and marker, rather than in its own column
 * @attr no-expansion - Removes the toggles and their column, so that no details can be shown
 *
 * @csspart day - One day's heading and events
 * @csspart day-label - The heading naming the day
 * @csspart events - The list of one day's events
 * @csspart event - A single event
 * @csspart toggle - The button that shows an event's details
 * @csspart entry - The time, marker and summary, which flow together as one block when `narrow`
 * @csspart time - The time of day at which the event happened
 * @csspart marker - The dot on the rail; also has the part `info`, `warning` or `danger`
 * @csspart summary - The one-sentence description of the event
 * @csspart actor - The user who caused the event
 * @csspart action - The link to the event's own page
 * @csspart target - The name of the affected object
 * @csspart client-ip - The address the event came from
 * @csspart message - The first line of the event's message
 * @csspart details - The container for the expanded `ak-event-info`
 *
 * See the `EventTimeline.root.css` file in this folder for the CSS Custom Properties that control
 * the appearance of this component.
 */

export class EventTimeline extends LitElement {
    static readonly styles = [Styles];

    @property({ attribute: false })
    public events: EventWithContext[] = [];

    /* Reflected because the styles use it */
    @property({ type: Boolean, reflect: true })
    public narrow = false;

    /* Reflected because the styles use it */
    @property({ type: Boolean, reflect: true })
    public compact = false;

    /* Reflected because the styles also use it, to remove the toggle's column */
    @property({ type: Boolean, attribute: "no-expansion", reflect: true })
    public noExpansion = false;

    @state()
    protected expanded: ReadonlySet<string> = new Set();

    #toggle(pk: string, open: boolean) {
        const expanded = new Set(this.expanded);
        expanded[open ? "add" : "delete"](pk);
        this.expanded = expanded;
    }

    public getFormatter(options: Intl.DateTimeFormatOptions = {}) {
        return new Intl.DateTimeFormat(document.documentElement.lang || undefined, options).format;
    }

    private get eventsByDay(): DaysEvents[] {
        const sorted = this.events.toSorted((a, b) => b.created.getTime() - a.created.getTime());
        const days = Map.groupBy(sorted, ({ created }) => new Date(created).setHours(0, 0, 0, 0));

        return Array.from(days, ([day, events]) => [new Date(day), events] satisfies DaysEvents);
    }

    protected renderSummary(event: EventWithContext): SlottedTemplateResult {
        const { message } = event.context;
        const target = targetName(event);

        return html`<div part="summary">
            <span part="actor">${renderEventUser(event)}</span>
            ·
            <a part="action" href=${toAdminInterface(`events/log/${event.pk}`)}
                >${actionToLabel(event.action)}</a
            >
            ${target ? html`<span part="target">${target}</span>` : nothing}
            ${event.clientIp ? html`<span part="client-ip">· ${event.clientIp}</span>` : nothing}
            ${
                message && typeof message === "string"
                    ? html`<div part="message">${message}</div>`
                    : nothing
            }
        </div>`;
    }

    protected renderEvent(event: EventWithContext, time: string): SlottedTemplateResult {
        const expanded = !this.noExpansion && this.expanded.has(event.pk);

        const label = msg(str`Details of ${actionToLabel(event.action)}, ${time}`, {
            id: "events.timeline.details.aria-label",
        });

        return html`<li part="event">
            ${
                this.noExpansion
                    ? nothing
                    : html`<ak-expansion-toggle
                          part="toggle"
                          open-label=${label}
                          close-label=${label}
                          ?expanded=${expanded}
                          @toggle=${(ev: ToggleEvent) =>
                              this.#toggle(event.pk, ev.newState === "open")}
                      ></ak-expansion-toggle>`
            }
            <div part="entry">
                <time part="time" datetime=${event.created.toISOString()}>${time}</time>
                <span part="marker ${actionSeverity(event.action)}"></span>
                ${this.renderSummary(event)}
            </div>
            ${
                expanded
                    ? html`<div part="details">
                          <ak-section-card>
                              <ak-event-info .event=${event}></ak-event-info>
                          </ak-section-card>
                      </div>`
                    : nothing
            }
        </li>`;
    }

    protected override render(): SlottedTemplateResult {
        if (!this.events.length) {
            return html`<ak-empty-state
                ><span>${msg("No Events found.")}</span>
                <div slot="body">${msg("No matching events could be found.")}</div>
            </ak-empty-state>`;
        }

        const dateFormat = this.getFormatter({ dateStyle: "full" });
        const timeFormat = this.getFormatter({ timeStyle: "short" });

        return html`${repeat(
            this.eventsByDay,
            ([day]) => dateFormat(day), // Strings are more reliable than object identities.
            ([day, events]) =>
                html`<section part="day">
                    <h3 part="day-label">${dateFormat(day)}</h3>
                    <ol part="events" role="list">
                        ${repeat(
                            events,
                            ({ pk }) => pk,
                            (event) => this.renderEvent(event, timeFormat(event.created)),
                        )}
                    </ol>
                </section>`,
        )}`;
    }
}
