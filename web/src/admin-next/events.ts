/**
 * Activity: the audit log as a live, filterable story rather than a table.
 */

import { events } from "./api.js";
import { timeline } from "./parts.js";
import { href, View } from "./ui.js";

import type { Event as AkEvent, EventActions } from "@goauthentik/api";

import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

/** Named lenses over event actions. */
const lenses: Record<string, EventActions[]> = {
    "Sign-ins": ["login", "logout", "authorize_application"],
    "Failures": ["login_failed", "suspicious_request", "authenticator_locked"],
    "Changes": ["model_created", "model_updated", "model_deleted", "user_write", "password_set"],
    "Sensitive actions": [
        "impersonation_started",
        "impersonation_ended",
        "secret_view",
        "secret_rotate",
    ],
    "Errors": [
        "system_exception",
        "policy_exception",
        "property_mapping_exception",
        "system_task_exception",
        "configuration_error",
    ],
    "Access requests": [
        "access_request_created",
        "access_request_approved",
        "access_request_denied",
        "access_request_revoked",
    ],
};

@customElement("ak-next-events")
export class Events extends View<{ list: AkEvent[]; next: boolean }> {
    /** Single action from the URL, e.g. links from Pulse. */
    @property() action?: string;
    @state() private lens?: string;
    @state() private q = "";
    @state() private live = true;
    private page = 1;
    private timer?: number;
    protected reloadOn = ["action", "lens", "q"];

    private query(page: number) {
        return events.eventsEventsList({
            ordering: "-created",
            pageSize: 50,
            page,
            actions: this.lens ? lenses[this.lens] : undefined,
            action: this.lens ? undefined : this.action,
            search: this.q || undefined,
        });
    }

    protected load = async () => {
        this.page = 1;
        const r = await this.query(1);

        return { list: r.results, next: !!r.pagination.next };
    };

    private async more() {
        const r = await this.query(++this.page);
        this.data = { list: [...this.data!.list, ...r.results], next: !!r.pagination.next };
    }

    connectedCallback() {
        super.connectedCallback();

        // ponytail: polling the first page; move to the ws/client channel for real push.
        this.timer = window.setInterval(async () => {
            if (!this.live || !this.data || this.page > 1) return;
            const r = await this.query(1);
            this.data = { list: r.results, next: !!r.pagination.next };
        }, 10000);
    }

    disconnectedCallback() {
        super.disconnectedCallback();
        clearInterval(this.timer);
    }

    protected view({ list, next }: { list: AkEvent[]; next: boolean }) {
        return html`<div class="page-head">
                <div>
                    <h1>Activity</h1>
                    <p>
                        Everything that happened, newest first. Click an entry for the full record.
                    </p>
                </div>
                <div class="row">
                    <input
                        class="search"
                        type="search"
                        placeholder="Search user, app, IP…"
                        .value=${this.q}
                        @change=${(e: Event) => (this.q = (e.target as HTMLInputElement).value)}
                    />
                    <button
                        class="chip"
                        aria-pressed=${this.live}
                        @click=${() => (this.live = !this.live)}
                    >
                        <span class="dot ${this.live ? "good" : ""}"></span> Live
                    </button>
                </div>
            </div>
            <div class="row" style="margin-bottom:16px">
                ${Object.keys(lenses).map(
                    (l) =>
                        html`<button
                            class="chip"
                            aria-pressed=${this.lens === l}
                            @click=${() => (this.lens = this.lens === l ? undefined : l)}
                        >
                            ${l}
                        </button>`,
                )}
                ${
                    this.action && !this.lens
                        ? html`<a class="chip info" href=${href("events")}
                              >Only “${this.action}” ×</a
                          >`
                        : nothing
                }
            </div>
            <section class="card">${timeline(list)}</section>
            ${next ? html`<p><button @click=${this.more}>Older</button></p>` : nothing}`;
    }
}
