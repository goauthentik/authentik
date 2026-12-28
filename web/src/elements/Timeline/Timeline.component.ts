import Styles from "./Timeline.styles";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFSwitch from "@patternfly/patternfly/components/Switch/switch.css";

import { SlottedTemplateResult } from "#elements/types";

import { ifDefined } from "lit-html/directives/if-defined.js";

import { msg } from "@lit/localize";
import { html, nothing, LitElement } from "lit";
import { property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { repeat } from "lit/directives/repeat.js";

export interface AppEvent {
    id: string; // Must be unique.
    created: Date;
    message: SlottedTemplateResult;
    severity?: string;
    expansion?: SlottedTemplateResult;
}

type DayEvents<T extends AppEvent = AppEvent> = [Date, T[]];

export class Timeline<T extends AppEvent = AppEvent> extends LitElement {
    static readonly styles = [Styles];

    @property({ type: Array, attribute: false })
    public events: T[] = [];

    @state()
    protected expanded: ReadonlySet<string> = new Set();

    #toggle(id: string, open: boolean) {
        const expanded = new Set(this.expanded);
        expanded[open ? "add" : "delete"](id);
        this.expanded = expanded;
    }

    #eventsByDay(): DayEvents<T>[] {
        const sorted = this.events.toSorted((a, b) => b.created.getTime() - a.created.getTime());
        const days = Map.groupBy(sorted, ({ created }) => new Date(created).setHours(0, 0, 0, 0));
        return Array.from(days, ([day, events]) => [new Date(day), events]);
    }

    public getFormatter(options: Intl.DateTimeFormatOptions = {}) {
        return new Intl.DateTimeFormat(Intl.DateTimeFormat().resolvedOptions().locale, options);
    }

    protected renderExpansion?(): SlottedTemplateResult;

    protected renderEmptyState() {
        return html`<ak-empty-state>
            <span>${msg("No events retrieved")}</span>
            <div slot="body">${msg("No matching events were found")}</div>
        </ak-empty-state>`;
    }

    protected renderWithExpansion(event: T, time: string) {
        const expanded = this.expanded.has(event.id);
        const severity = event.severity ?? "";
        return html`<li part="event">
            ${
                event.expansion
                    ? html`<ak-expansion-toggle
                          part="toggle"
                          open-label=${msg("open")}
                          close-label=${msg("close")}
                          ?expanded=${expanded}
                          @toggle=${(ev: ToggleEvent) => this.#toggle(event.id, ev.newState === "open")}
                      ></ak-expansion-toggle>`
                    : html`<div part="expansion-placeholder"></div>`
            }
            <time part="time" datetime=${event.created.toISOString()}>${time}</time>
            <span part="marker ${severity}"></span>
            ${event.message}
            ${expanded ? html`<div part="details">${event.expansion}</div>` : nothing}
        </li>`;
    }

    protected renderPlainEvent(event: T, time: string) {
        const severity = event.severity ?? "";
        return html`<li part="event">
            <time part="time" datetime=${event.created.toISOString()}>${time}</time>
            <span part="marker ${severity}"></span>
            ${event.message}
        </li>`;
    }

    protected renderEvent(event: T, time: string) {
        return this.renderExpansion
            ? this.renderWithExpansion(event, time)
            : this.renderPlainEvent(event, time);
    }

    protected renderTimeline(events: T[]) {
        const formatter = this.getFormatter({ timeStyle: "short" });
        const classes = classMap({ "no-expansion": !this.renderExpansion });

        return html`${repeat(
            this.#eventsByDay(),
            ([day]) => day,
            ([day, events]) =>
                html`<section part="day">
                    <h3 part="day-label">${day}</h3>
                    <ol part="events" class="${classes}">
                        ${repeat(
                            events,
                            ({ created }) => created,
                            (event) => this.renderEvent(event, formatter.format(event.created)),
                        )}
                    </ol>
                </section>`,
        )}`;
    }

    protected override render() {
        if (!this.events.length) {
            return this.renderEmptyState();
        }

        return this.renderTimeline(this.events);
    }
}
