/**
 * Applications as the centre of the graph: a gallery, and for each app the
 * full path a person takes to reach it — gates, provider, flows, outposts —
 * plus a simulator that answers "can this person get in?".
 */

import {
    call,
    camel,
    core,
    flows as flowsApi,
    idParams,
    Kind,
    kindFor,
    kindForMeta,
    outposts,
} from "./api.js";
import { startCreate } from "./library.js";
import { confirmDelete, RefPicker } from "./parts.js";
import { attempt, empty, href, humanize, icon, navigate, objectHref, sheet, View } from "./ui.js";

import type { Application, Flow, Outpost, PolicyTestResult } from "@goauthentik/api";

import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-next-apps")
export class Apps extends View<Application[]> {
    @state() private q = "";

    protected load = async () =>
        // ponytail: loads every app at once; paginate when installs routinely exceed a few hundred.
        (await core.coreApplicationsList({ pageSize: 1000, ordering: "name" })).results;

    protected view(apps: Application[]) {
        const q = this.q.toLowerCase();

        const shown = apps.filter(
            (a) =>
                !q || `${a.name} ${a.slug} ${a.metaPublisher} ${a.group}`.toLowerCase().includes(q),
        );

        const groups = Map.groupBy(shown, (a) => a.group || "");
        const orphans = apps.filter((a) => !a.provider).length;

        return html`<div class="page-head">
                <div>
                    <h1>Applications</h1>
                    <p>
                        ${apps.length}
                        applications${
                            orphans
                                ? html` ·
                                      <span style="color:var(--warn)"
                                          >${orphans} not connected to a provider</span
                                      >`
                                : nothing
                        }
                    </p>
                </div>
                <div class="row">
                    <input
                        class="search"
                        type="search"
                        placeholder="Find an app…"
                        @input=${(e: Event) => (this.q = (e.target as HTMLInputElement).value)}
                    />
                    <button
                        class="primary"
                        @click=${() => startCreate(kindFor("core/applications")!)}
                    >
                        Connect an app
                    </button>
                </div>
            </div>
            ${
                shown.length
                    ? [...groups].map(
                          ([group, list]) =>
                              html`<section class="section">
                                  ${group ? html`<h2>${group}</h2>` : nothing}
                                  <div class="grid">
                                      ${list.map(
                                          (a) =>
                                              html`<a
                                                  class="card row"
                                                  style="flex-wrap:nowrap"
                                                  href=${href(`apps/${a.slug}`)}
                                              >
                                                  ${icon(a.name, a.metaIconUrl)}
                                                  <div style="min-width:0">
                                                      <div><b>${a.name}</b></div>
                                                      <div class="muted" style="font-size:12.5px">
                                                          ${
                                                              a.providerObj
                                                                  ? a.providerObj.verboseName
                                                                  : html`<span
                                                                        style="color:var(--warn)"
                                                                        >No provider</span
                                                                    >`
                                                          }${a.metaPublisher ? ` · ${a.metaPublisher}` : ""}
                                                      </div>
                                                  </div>
                                              </a>`,
                                      )}
                                  </div>
                              </section>`,
                      )
                    : empty(this.q ? "No app matches." : "No applications yet.")
            }`;
    }
}

interface AppData {
    app: Application;
    providerKind?: Kind;
    provider?: any;
    flows: Flow[];
    outposts: Outpost[];
}

const flowFields = ["authentication_flow", "authorization_flow", "invalidation_flow"];

@customElement("ak-next-app")
export class AppPage extends View<AppData> {
    @property() slug = "";
    @state() private test?: PolicyTestResult;
    protected reloadOn = ["slug"];

    protected load = async (): Promise<AppData> => {
        let app: Application;

        if (/^[0-9a-f-]{36}$/.test(this.slug)) {
            // Links from generic pages carry the pk; applications are addressed by slug.
            const all = await core.coreApplicationsList({ pageSize: 1000 });
            app = all.results.find((a) => a.pk === this.slug)!;
            history.replaceState(null, "", href(`apps/${app.slug}`));
        } else app = await core.coreApplicationsRetrieve({ slug: this.slug });

        const providerKind = kindForMeta(app.providerObj?.metaModelName);

        const provider =
            providerKind && app.provider
                ? await call(providerKind.retrieve!, idParams(providerKind, String(app.provider)))
                : undefined;

        const flowIds: string[] = flowFields.map((f) => provider?.[camel(f)]).filter(Boolean);

        const [flows, ops] = await Promise.all([
            Promise.all(
                flowIds.map((id) =>
                    flowsApi.flowsInstancesList({ flowUuid: id }).then((r) => r.results[0]),
                ),
            ),
            app.provider
                ? outposts.outpostsInstancesList({ providersByPk: [app.provider] })
                : undefined,
        ]);

        return {
            app,
            providerKind,
            provider,
            flows: flows.filter(Boolean),
            outposts: ops?.results ?? [],
        };
    };

    private async simulate(user: number) {
        this.test = await core.coreApplicationsCheckAccessRetrieve({
            slug: this.data!.app.slug,
            forUser: user,
        });
    }

    private async attachProvider() {
        const app = this.data!.app;

        const created = await sheet<any>(
            "Attach a provider",
            html`<p class="muted">Pick an existing provider, or create a new one.</p>
                <ak-next-ref
                    .kind=${kindFor("providers/all")!}
                    @change=${(e: Event) =>
                        e.target!.dispatchEvent(
                            new CustomEvent("created", {
                                detail: { pk: (e.target as RefPicker).value },
                                bubbles: true,
                            }),
                        )}
                ></ak-next-ref>
                <span
                    ><button
                        @click=${async (e: Event) => {
                            const target = e.target!;

                            const p = await startCreate(
                                kindFor("providers/all")!,
                                { name: app.name },
                                false,
                            );

                            if (p)
                                target.dispatchEvent(
                                    new CustomEvent("created", { detail: p, bubbles: true }),
                                );
                        }}
                    >
                        Create a new provider
                    </button></span
                >`,
        );

        if (!created) return;

        await attempt("Provider attached", () =>
            core.coreApplicationsPartialUpdate({
                slug: app.slug,
                patchedApplicationRequest: { provider: created.pk },
            }),
        );

        this.reload();
    }

    protected view({ app, providerKind, provider, flows, outposts: ops }: AppData) {
        const appKind = kindFor("core/applications")!;

        return html`<div class="page-head">
                <div class="row" style="gap:16px;flex-wrap:nowrap">
                    ${icon(app.name, app.metaIconUrl)}
                    <div>
                        <a class="eyebrow" href=${href("apps")}
                            >Applications${app.group ? ` / ${app.group}` : ""}</a
                        >
                        <h1>${app.name}</h1>
                        ${app.metaDescription ? html`<p>${app.metaDescription}</p>` : nothing}
                    </div>
                </div>
                <div class="row">
                    ${
                        app.launchUrl
                            ? html`<a
                                  class="btn"
                                  href=${app.launchUrl}
                                  target="_blank"
                                  rel="noopener"
                                  >Open ↗</a
                              >`
                            : nothing
                    }
                    <button
                        class="danger"
                        @click=${async () => (await confirmDelete(appKind, app)) && navigate(href("apps"))}
                    >
                        Delete
                    </button>
                </div>
            </div>

            <section class="section">
                <h2>How people get in</h2>
                <div class="path">
                    <div class="node">
                        <div class="card">
                            <div class="eyebrow">1 · Who</div>
                            <ak-next-gates
                                target=${app.pbmUuid}
                                mode=${app.policyEngineMode ?? "any"}
                            ></ak-next-gates>
                        </div>
                    </div>
                    <div class="node">
                        <div class="card">
                            <div class="eyebrow">2 · How they sign in</div>
                            ${
                                flows.length
                                    ? html`<div class="stack" style="gap:6px">
                                          ${flows.map(
                                              (f) =>
                                                  html`<a
                                                      class="chip"
                                                      href=${href(`flows/${f.slug}`)}
                                                      >${humanize(f.designation)}: ${f.name}</a
                                                  >`,
                                          )}
                                      </div>`
                                    : html`<p class="muted">The brand's default flows.</p>`
                            }
                        </div>
                    </div>
                    <div class="node">
                        <div class="card">
                            <div class="eyebrow">3 · Protocol</div>
                            ${
                                provider
                                    ? html`<a href=${objectHref(providerKind, String(provider.pk))}>
                                          <b>${provider.name}</b>
                                          <div class="muted">${provider.verboseName}</div>
                                      </a>`
                                    : html`<p style="color:var(--warn)">
                                              Not connected — nobody can sign in.
                                          </p>
                                          <button class="primary" @click=${this.attachProvider}>
                                              Attach a provider
                                          </button>`
                            }
                        </div>
                    </div>
                    ${
                        ops.length
                            ? html`<div class="node">
                                  <div class="card">
                                      <div class="eyebrow">4 · Served by</div>
                                      ${ops.map(
                                          (o) =>
                                              html`<a
                                                  class="chip"
                                                  href=${objectHref("outposts/instances", o.pk)}
                                                  >${o.name} (${o.type})</a
                                              >`,
                                      )}
                                  </div>
                              </div>`
                            : nothing
                    }
                </div>
            </section>

            <div class="cols section">
                <div class="stack">
                    <section class="card">
                        <h2>Try it as someone</h2>
                        <p class="muted" style="margin-top:0">
                            Runs this application's gates for a person without signing in as them.
                        </p>
                        <ak-next-ref
                            .kind=${kindFor("core/users")!}
                            @change=${(e: Event) => {
                                const id = (e.target as RefPicker).value as number;
                                (e.target as RefPicker).value = null;

                                if (id) this.simulate(id);
                            }}
                        ></ak-next-ref>
                        ${
                            this.test
                                ? html`<div class="stack" style="margin-top:12px">
                                      <span
                                          class="chip ${this.test.passing ? "good" : "bad"}"
                                          style="align-self:start"
                                      >
                                          ${this.test.passing ? "Access granted" : "Access denied"}
                                      </span>
                                      ${this.test.messages.map((m) => html`<span>${m}</span>`)}
                                      ${
                                          this.test.logMessages.length
                                              ? html`<details>
                                                    <summary class="muted">Evaluation log</summary>
                                                    <pre>
${this.test.logMessages.map((l) => `${l.event}\n`)}</pre>
                                                </details>`
                                              : nothing
                                      }
                                  </div>`
                                : nothing
                        }
                    </section>

                    <section class="card">
                        <h2>Application</h2>
                        <ak-next-properties
                            .kind=${appKind}
                            .object=${app}
                            .only=${["name", "slug", "group", "meta_launch_url", "open_in_new_tab", "meta_description", "meta_publisher", "meta_icon", "meta_hide", "policy_engine_mode", "provider", "backchannel_providers"]}
                            @updated=${(e: CustomEvent<Application>) => e.detail.slug !== app.slug && navigate(href(`apps/${e.detail.slug}`))}
                        ></ak-next-properties>
                    </section>

                    ${
                        provider
                            ? html`<section class="card">
                                  <header>
                                      <h2>${provider.verboseName}</h2>
                                      <a
                                          class="link"
                                          href=${objectHref(providerKind, String(provider.pk))}
                                          >Open provider →</a
                                      >
                                  </header>
                                  <ak-next-properties
                                      .kind=${providerKind!}
                                      .object=${provider}
                                  ></ak-next-properties>
                              </section>`
                            : nothing
                    }
                </div>
                <div class="stack">
                    <section class="card">
                        <h2>Recent activity</h2>
                        <ak-next-activity pk=${app.pk} limit="15"></ak-next-activity>
                    </section>
                </div>
            </div>`;
    }
}
