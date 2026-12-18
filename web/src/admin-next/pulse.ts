/**
 * Pulse: the home page. Instead of a grid of status cards it answers "does
 * anything need me?" first, then shows how the system is being used.
 */

import { admin, core, crypto, events, outposts, tasks } from "./api.js";
import { timeline } from "./parts.js";
import { ago, href, objectHref, View } from "./ui.js";

import type { Event, EventTopPerUser, EventVolume } from "@goauthentik/api";

import { html, nothing, TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";

interface Attention {
    severity: "bad" | "warn" | "info";
    title: string | TemplateResult;
    detail: string | TemplateResult;
    link?: string;
}

interface PulseData {
    attention: Attention[];
    volume: EventVolume[];
    topApps: EventTopPerUser[];
    users: number;
    apps: number;
    recent: Event[];
}

const settle = async <T>(p: Promise<T>): Promise<T | undefined> => p.catch(() => undefined);

async function attention(): Promise<Attention[]> {
    const items: Attention[] = [];

    const [version, status, workers, certs, outpostList, system] = await Promise.all([
        settle(admin.adminVersionRetrieve()),
        settle(tasks.tasksTasksStatusRetrieve()),
        settle(tasks.tasksWorkersList()),
        settle(crypto.cryptoCertificatekeypairsList({ pageSize: 100 })),
        settle(outposts.outpostsInstancesList({ pageSize: 100 })),
        settle(admin.adminSystemRetrieve()),
    ]);

    if (workers && !workers.length)
        items.push({
            severity: "bad",
            title: "No workers are connected",
            detail: "Background tasks such as email, outpost deployment and sync are not running.",
        });

    for (const w of workers ?? [])
        if (!w.versionMatching)
            items.push({
                severity: "warn",
                title: `Worker ${w.workerId} runs ${w.version}`,
                detail: "Its version doesn't match the server.",
            });

    if (status?.error)
        items.push({
            severity: "bad",
            title: `${status.error} background tasks failed`,
            detail: "Open the task log to see what went wrong and retry.",
            link: href("library", { kind: "tasks/tasks" }),
        });

    if (status?.warning)
        items.push({
            severity: "warn",
            title: `${status.warning} background tasks finished with warnings`,
            detail: "",
            link: href("library", { kind: "tasks/tasks" }),
        });

    const soon = Date.now() + 30 * 86400_000;

    for (const c of certs?.results ?? []) {
        if (!c.certExpiry || c.certExpiry.getTime() > soon) continue;
        const expired = c.certExpiry.getTime() < Date.now();

        items.push({
            severity: expired ? "bad" : "warn",
            title: `Certificate ${c.name} ${expired ? "expired" : "expires"} ${ago(c.certExpiry)}`,
            detail: c.certSubject ?? "",
            link: objectHref("crypto/certificatekeypairs", c.pk),
        });
    }

    const health = await Promise.all(
        (outpostList?.results ?? []).map(async (o) => ({
            o,
            h: await settle(outposts.outpostsInstancesHealthList({ uuid: o.pk })),
        })),
    );

    for (const { o, h } of health) {
        if (h && !h.length && o.providers.length)
            items.push({
                severity: "bad",
                title: `Outpost ${o.name} has no running instances`,
                detail: `${o.providers.length} providers depend on it.`,
                link: objectHref("outposts/instances", o.pk),
            });

        if (h?.some((x) => x.versionOutdated))
            items.push({
                severity: "warn",
                title: `Outpost ${o.name} is out of date`,
                detail: `Expected ${h[0].versionShould}.`,
                link: objectHref("outposts/instances", o.pk),
            });
    }

    if (system && !system.httpIsSecure)
        items.push({
            severity: "warn",
            title: "This connection isn't using HTTPS",
            detail: "Cookies and tokens may be sent in clear text, or the reverse proxy isn't forwarding the scheme.",
        });

    if (version?.outdated)
        items.push({
            severity: "info",
            title: `authentik ${version.versionLatest.version ?? ""} is available`,
            detail: `You're on ${version.versionCurrent}.`,
        });

    const rank = { bad: 0, warn: 1, info: 2 };

    return items.sort((a, b) => rank[a.severity] - rank[b.severity]);
}

@customElement("ak-next-pulse")
export class Pulse extends View<PulseData> {
    private timer?: number;

    protected load = async (): Promise<PulseData> => {
        const [att, volume, topApps, users, apps, recent] = await Promise.all([
            attention(),
            events.eventsEventsVolumeList({ actions: ["login", "login_failed"], historyDays: 7 }),
            settle(events.eventsEventsTopPerUserList({ action: "authorize_application", topN: 6 })),
            core.coreUsersList({ pageSize: 1, isActive: true }),
            core.coreApplicationsList({ pageSize: 1 }),
            events.eventsEventsList({ ordering: "-created", pageSize: 12 }),
        ]);

        return {
            attention: att,
            volume,
            topApps: topApps ?? [],
            users: users.pagination.count,
            apps: apps.pagination.count,
            recent: recent.results,
        };
    };

    connectedCallback() {
        super.connectedCallback();

        // ponytail: polling; switch to the ws/client channel if this needs to be instant.
        this.timer = window.setInterval(async () => {
            if (!this.data) return;
            const recent = await events.eventsEventsList({ ordering: "-created", pageSize: 12 });
            this.data = { ...this.data, recent: recent.results };
        }, 15000);
    }

    disconnectedCallback() {
        super.disconnectedCallback();
        clearInterval(this.timer);
    }

    private days(volume: EventVolume[], action: string): number[] {
        const days = Array.from({ length: 7 }, (_, i) =>
            new Date(Date.now() - (6 - i) * 86400_000).toDateString(),
        );

        const out = days.map(() => 0);

        for (const v of volume)
            if (v.action === action) {
                const i = days.indexOf(v.time.toDateString());

                if (i >= 0) out[i] += v.count;
            }

        return out;
    }

    private spark(values: number[]) {
        const max = Math.max(1, ...values);

        return html`<div class="spark" aria-hidden="true">
            ${values.map((v) => html`<span style="height:${(v / max) * 100}%" title=${v}></span>`)}
        </div>`;
    }

    protected view(d: PulseData) {
        const logins = this.days(d.volume, "login");
        const failed = this.days(d.volume, "login_failed");
        const sum = (a: number[]) => a.reduce((x, y) => x + y, 0);
        const failRate = sum(logins) + sum(failed) ? sum(failed) / (sum(logins) + sum(failed)) : 0;
        const hour = new Date().getHours();
        const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
        const bad = d.attention.filter((a) => a.severity === "bad").length;

        return html`<div class="page-head">
                <div>
                    <h1>${greeting}.</h1>
                    <p>
                        ${
                            bad
                                ? html`<b style="color:var(--bad)"
                                      >${bad} thing${bad === 1 ? "" : "s"}
                                      need${bad === 1 ? "s" : ""} your attention.</b
                                  >`
                                : d.attention.length
                                  ? "Nothing is broken, but there are a few things to look at."
                                  : "Everything looks healthy."
                        }
                    </p>
                </div>
            </div>

            ${
                d.attention.length
                    ? html`<section class="entities attention" style="margin-bottom:28px">
                          ${d.attention.map(
                              (a) =>
                                  html`<a
                                      href=${a.link ?? "#"}
                                      @click=${(e: MouseEvent) => !a.link && e.preventDefault()}
                                  >
                                      <span class="sev ${a.severity}"></span>
                                      <div class="grow">
                                          <div><b>${a.title}</b></div>
                                          ${a.detail ? html`<div class="muted">${a.detail}</div>` : nothing}
                                      </div>
                                      ${a.link ? html`<span class="muted">→</span>` : nothing}
                                  </a>`,
                          )}
                      </section>`
                    : nothing
            }

            <div class="kpis">
                <a class="card kpi" href=${href("events", { action: "login" })}>
                    <div class="eyebrow">Logins, 7 days</div>
                    <div class="n">${sum(logins).toLocaleString()}</div>
                    ${this.spark(logins)}
                </a>
                <a class="card kpi" href=${href("events", { action: "login_failed" })}>
                    <div class="eyebrow">Failed logins</div>
                    <div class="n" style=${failRate > 0.2 ? "color:var(--bad)" : ""}>
                        ${sum(failed).toLocaleString()}
                    </div>
                    <div class="muted">${(failRate * 100).toFixed(1)}% of attempts</div>
                </a>
                <a class="card kpi" href=${href("people")}>
                    <div class="eyebrow">Active people</div>
                    <div class="n">${d.users.toLocaleString()}</div>
                </a>
                <a class="card kpi" href=${href("apps")}>
                    <div class="eyebrow">Applications</div>
                    <div class="n">${d.apps.toLocaleString()}</div>
                </a>
            </div>

            <div class="cols section">
                <section class="card">
                    <header>
                        <h2>Happening now</h2>
                        <a class="link" href=${href("events")}>All activity →</a>
                    </header>
                    ${timeline(d.recent)}
                </section>
                <section class="card">
                    <h2>Most used apps</h2>
                    ${
                        d.topApps.length
                            ? html`<div class="stack">
                                  ${d.topApps.map((t) => {
                                      const max = d.topApps[0].countedEvents || 1;

                                      return html`<a
                                          href=${href(`apps/${t.application.slug ?? t.application.pk}`)}
                                      >
                                          <div class="row" style="justify-content:space-between">
                                              <span>${t.application.name}</span>
                                              <span class="muted">${t.uniqueUsers} people</span>
                                          </div>
                                          <div
                                              style="height:6px;background:var(--surface-2);border-radius:3px"
                                          >
                                              <div
                                                  style="height:100%;width:${(t.countedEvents / max) * 100}%;background:var(--accent);border-radius:3px"
                                              ></div>
                                          </div>
                                      </a>`;
                                  })}
                              </div>`
                            : html`<p class="muted">No application has been opened this week.</p>`
                    }
                </section>
            </div>`;
    }
}
