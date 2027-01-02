/**
 * @file Implementation code for the EventHistory component
 */

import "#admin/components/ak-event-timeline";
import "#elements/ak-toggle-group";
import "#elements/Alert";
import "#elements/EmptyState";
import "#elements/table/TableSearch";
import Styles from "./EventHistory.styles";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFSwitch from "@patternfly/patternfly/components/Switch/switch.css";

import { aki } from "#common/api/client";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { AKRefreshEvent, EventWithContext } from "#common/events";

import type { ToggleGroupEvent } from "#elements/ak-toggle-group";
import { AKElement } from "#elements/Base";
import { listen } from "#elements/decorators/listen";

import { EventActions, EventsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";
import { property, state } from "lit/decorators.js";

export const PAGE_SIZE = 50;
const POLL_INTERVAL_MS = 10_000;

// Every ten seconds, only when "live"

interface Category {
    label: string;
    actions?: EventActions[];
}

const EA = EventActions;

export const CATEGORIES: Record<string, Category> = {
    all: {
        label: msg("All", { id: "events.history.category.all.label" }),
    },
    signIns: {
        label: msg("Sign-ins", { id: "events.history.category.sign-ins.label" }),
        actions: [EA.Login, EA.Logout, EA.AuthorizeApplication],
    },
    failures: {
        label: msg("Failures", { id: "events.history.category.failures.label" }),
        actions: [EA.LoginFailed, EA.SuspiciousRequest, EA.AuthenticatorLocked],
    },
    changes: {
        label: msg("Changes", { id: "events.history.category.changes.label" }),
        actions: [EA.ModelCreated, EA.ModelUpdated, EA.ModelDeleted, EA.UserWrite, EA.PasswordSet],
    },
    sensitive: {
        label: msg("Sensitive actions", { id: "events.history.category.sensitive.label" }),
        actions: [EA.ImpersonationStarted, EA.ImpersonationEnded, EA.SecretView, EA.SecretRotate],
    },
    errors: {
        label: msg("Errors", { id: "events.history.category.errors.label" }),
        actions: [
            EA.SystemException,
            EA.PolicyException,
            EA.PropertyMappingException,
            EA.SystemTaskException,
            EA.ConfigurationError,
        ],
    },
    accessRequests: {
        label: msg("Access requests", { id: "events.history.category.access-requests.label" }),
        actions: [
            EA.AccessRequestCreated,
            EA.AccessRequestApproved,
            EA.AccessRequestDenied,
            EA.AccessRequestRevoked,
        ],
    },
};

/**
 * Event History
 *
 * The event log as a searchable, filterable history, newest first. Renders the timeline using
 * `ak-event-timeline`.
 *
 * @element ak-event-history
 *
 * @attr live - Checks for new events every ten seconds, and shows a switch to pause that
 *
 * @csspart toolbar - The row holding the search field, the categories and the live switch
 * @csspart search - The search field
 * @csspart categories - A scrolling container around the category toggles
 * @csspart live - The toggle that turns live updates on and off
 * @csspart timeline - The `ak-event-timeline`
 * @csspart older - The button that loads the next page of older events
 *
 * See the `EventHistory.root.css` file in this folder for the CSS Custom Properties that control
 * the appearance of this component.
 */
export class EventHistory extends AKElement {
    static readonly styles = [PFButton, PFSwitch, Styles];

    @property({ type: Boolean })
    live = false;

    @state()
    protected events: EventWithContext[] | null = null;

    @state()
    protected error: APIError | null = null;

    @state()
    protected category = "all";

    @state()
    protected liveActive = true;

    @state()
    protected hasOlder = false;

    @state()
    protected loadingOlder = false;

    protected search = "";

    // The last page of the event log included in `events`.
    #page = 1;

    // Incremented to make any response still in flight irrelevant.
    #generation = 0;

    #pollTimer = -1;

    public override connectedCallback() {
        super.connectedCallback();
        this.refresh();

        this.#pollTimer = window.setInterval(() => {
            if (this.live && this.liveActive && !document.hidden) this.refresh();
        }, POLL_INTERVAL_MS);
    }

    public override disconnectedCallback() {
        super.disconnectedCallback();
        window.clearInterval(this.#pollTimer);
    }

    /**
     * Fetch a page of the event log.
     *
     * @returns `null` if the request failed or its response is no longer relevant.
     */
    async #fetch(page: number) {
        const generation = this.#generation;

        try {
            const { results, pagination } = await aki(EventsApi).eventsEventsList({
                ordering: "-created",
                page,
                pageSize: PAGE_SIZE,
                actions: CATEGORIES[this.category].actions,
                search: this.search || undefined,
            });

            if (generation !== this.#generation) return null;

            this.error = null;

            return { events: results as EventWithContext[], hasNext: !!pagination.next };
        } catch (error) {
            const parsedError = await parseAPIResponseError(error);

            if (generation === this.#generation) this.error = parsedError;

            return null;
        }
    }

    /**
     * Fetch the newest events, keeping any older pages the user has loaded.
     */
    @listen(AKRefreshEvent)
    protected async refresh() {
        if (this.loadingOlder) return;

        const latest = await this.#fetch(1);

        if (!latest) return;

        const known = new Set(this.events?.map(({ pk }) => pk));
        const unseen = latest.events.filter(({ pk }) => !known.has(pk));

        // If the whole page is new there may be more events between it and what we have, so start
        // over rather than show a history with a hole in it.
        if (this.#page > 1 && unseen.length < latest.events.length) {
            this.events = [...unseen, ...(this.events ?? [])];

            return;
        }

        this.events = latest.events;
        this.hasOlder = latest.hasNext;
        this.#page = 1;
    }

    protected loadOlder = async () => {
        if (this.loadingOlder) return;

        const generation = ++this.#generation;
        const known = new Set(this.events?.map(({ pk }) => pk));
        let older: EventWithContext[] = [];

        this.loadingOlder = true;

        // Events recorded since the last fetch will push older ones onto later pages, so a page can
        // show the same event multiple times. Fetch until we have something new to show.
        do {
            const response = await this.#fetch(this.#page + 1);

            if (!response) break;

            this.#page++;
            this.hasOlder = response.hasNext;
            older = response.events.filter(({ pk }) => !known.has(pk));
        } while (!older.length && this.hasOlder);

        if (generation !== this.#generation) return;

        this.events = [...(this.events ?? []), ...older];
        this.loadingOlder = false;
    };

    #restart() {
        this.#generation++;
        this.#page = 1;
        this.events = null;
        this.error = null;
        this.hasOlder = false;
        this.loadingOlder = false;

        return this.refresh();
    }

    #searchListener = (value: string) => {
        this.search = value;
        this.#restart();
    };

    #categoryListener = (event: ToggleGroupEvent) => {
        this.category = event.value;
        this.#restart();
    };

    #liveListener = (event: Event) => {
        this.liveActive = (event.target as HTMLInputElement).checked;

        if (this.liveActive) this.refresh();
    };

    protected renderToolbar() {
        return html`<div part="toolbar">
            <ak-table-search
                part="search"
                label=${msg("Search events", { id: "events.history.search.label" })}
                .onSearch=${this.#searchListener}
            ></ak-table-search>
            <div part="categories">
                <ak-toggle-group
                    aria-label=${msg("Event category", { id: "events.history.category.aria-label" })}
                    value=${this.category}
                    compact
                    @ak-toggle=${this.#categoryListener}
                >
                    ${Object.entries(CATEGORIES).map(
                        ([key, { label }]) => html`<option value=${key}>${label}</option>`,
                    )}
                </ak-toggle-group>
            </div>
            ${
                this.live
                    ? html` <label class="pf-c-switch" part="live">
                          <input
                              class="pf-c-switch__input"
                              type="checkbox"
                              role="switch"
                              .checked=${this.liveActive}
                              @change=${this.#liveListener}
                          />
                          <span class="pf-c-switch__toggle"></span>
                          <span class="pf-c-switch__label"
                              >${msg("Live", { id: "events.history.live.label" })}</span
                          >
                      </label>`
                    : nothing
            }
        </div>`;
    }

    protected renderEvents() {
        const { events, error } = this;

        if (!events) {
            return error
                ? html`<ak-empty-state icon="fa-ban"
                      ><span>${msg("Failed to fetch objects.")}</span>
                      <div slot="body">${pluckErrorDetail(error)}</div>
                  </ak-empty-state>`
                : html`<ak-empty-state default-label></ak-empty-state>`;
        }

        return html`${
                error
                    ? html`<ak-alert inline level="warning">${pluckErrorDetail(error)}</ak-alert>`
                    : nothing
            }
            <ak-event-timeline part="timeline" .events=${events}></ak-event-timeline>
            ${
                this.hasOlder
                    ? html`<button
                          class="pf-c-button pf-m-secondary"
                          part="older"
                          type="button"
                          aria-busy=${this.loadingOlder ? "true" : "false"}
                          @click=${this.loadOlder}
                      >
                          ${msg("Show older events", { id: "events.history.older.label" })}
                      </button>`
                    : nothing
            }`;
    }

    protected override render() {
        return html`${this.renderToolbar()}${this.renderEvents()}`;
    }
}
