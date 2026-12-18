/**
 * The Library: every model the API exposes, reached through the schema engine.
 * Purpose-built pages (apps, people, flows) take over where they exist.
 */

import {
    call,
    camel,
    identify,
    idParams,
    Kind,
    kindFor,
    kindForMeta,
    kinds,
    libraryKinds,
    schemaOf,
} from "./api.js";
import { confirmDelete } from "./parts.js";
import { empty, href, humanize, icon, navigate, objectHref, sheet, toast, View } from "./ui.js";

import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

const tagLabels: Record<string, string> = {
    core: "Directory & apps",
    propertymappings: "Property mappings",
    rbac: "Roles & permissions",
    crypto: "Certificates & keys",
    managed: "Blueprints",
    rac: "Remote access",
    ssf: "Shared signals",
    tasks: "Background tasks",
};

/** Kinds that a polymorphic `x/all` collection can create, e.g. every concrete stage type. */
export const subtypes = (kind: Kind) =>
    [...kinds.values()].filter(
        (k) =>
            k.create &&
            !k.polymorphic &&
            k.key.startsWith(kind.key.replace(/all$/, "")) &&
            k.key !== kind.key,
    );

/**
 * Pick a subtype if needed, then show the create form. Navigates to the new object unless `go` is
 * false.
 */
export async function startCreate(kind: Kind, initial: Record<string, unknown> = {}, go = true) {
    let target = kind;

    if (kind.polymorphic) {
        const chosen = await sheet<Kind>(
            `New ${kind.label}`,
            html`<div
                class="grid"
                style="grid-template-columns:repeat(auto-fill,minmax(180px,1fr))"
            >
                ${subtypes(kind).map(
                    (k) =>
                        html`<button
                            class="card"
                            style="text-align:left"
                            @click=${(e: Event) =>
                                e.target!.dispatchEvent(
                                    new CustomEvent("created", { detail: k, bubbles: true }),
                                )}
                        >
                            ${k.label}
                        </button>`,
                )}
            </div>`,
        );

        if (!chosen) return undefined;
        target = chosen;
    }

    const created = await sheet<any>(
        `New ${target.label}`,
        html`<ak-next-create .kind=${target} .initial=${initial}></ak-next-create>`,
    );

    if (created) {
        toast(`${identify(created).name} created`);

        if (go) navigate(objectHref(target, identify(created).id));
    }

    return created;
}

@customElement("ak-next-library")
export class Library extends View<Kind[]> {
    @state() private q = "";
    protected load = async () => libraryKinds();

    protected view(all: Kind[]) {
        const q = this.q.toLowerCase();

        const shown = all.filter(
            (k) => !q || k.label.toLowerCase().includes(q) || k.key.includes(q),
        );

        const byTag = Map.groupBy(shown, (k) => k.tag);

        return html`<div class="page-head">
                <div>
                    <h1>Library</h1>
                    <p>
                        Every kind of object authentik knows about. Most of them are easier to reach
                        from where they're used.
                    </p>
                </div>
                <input
                    class="search"
                    type="search"
                    placeholder="Filter kinds…"
                    @input=${(e: Event) => (this.q = (e.target as HTMLInputElement).value)}
                />
            </div>
            <div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr))">
                ${[...byTag].map(
                    ([tag, list]) =>
                        html`<section class="card">
                            <h2>${tagLabels[tag] ?? humanize(tag)}</h2>
                            <div class="stack" style="gap:2px">
                                ${list.map(
                                    (k) =>
                                        html`<a
                                            class="row link"
                                            href=${href("library", { kind: k.key })}
                                            >${k.polymorphic ? html`<b>All ${k.label.replace(/^All /, "")}s</b>` : k.label}</a
                                        >`,
                                )}
                            </div>
                        </section>`,
                )}
            </div>`;
    }
}

/** Fields worth showing as a one-line summary of an object. */
function summary(kind: Kind, o: any): string {
    if (o.verboseName) return o.verboseName;
    const props = schemaOf(kind.model)?.properties ?? {};

    return Object.entries(props)
        .filter(
            ([n, p]) =>
                (p.type === "string" || p.$ref || p.allOf) &&
                !/^(pk|name|slug|uuid|component|meta_model_name|.*_url|.*_obj)$/.test(n) &&
                typeof o[camel(n)] === "string" &&
                o[camel(n)] &&
                o[camel(n)].length < 60,
        )
        .slice(0, 3)
        .map(([n]) => `${humanize(n)}: ${o[camel(n)]}`)
        .join(" · ");
}

@customElement("ak-next-collection")
export class Collection extends View<{ results: any[]; next: boolean }> {
    @property() kind = "";
    @state() private q = "";
    @state() private facet?: string;
    private page = 1;
    protected reloadOn = ["kind", "q"];

    protected load = async () => {
        this.page = 1;
        const res = await call(kindFor(this.kind)!.list!, { search: this.q, page_size: 50 });

        return { results: res.results, next: !!res.pagination.next };
    };

    private async more() {
        this.page += 1;

        const res = await call(kindFor(this.kind)!.list!, {
            search: this.q,
            page_size: 50,
            page: this.page,
        });

        this.data = {
            results: [...this.data!.results, ...res.results],
            next: !!res.pagination.next,
        };
    }

    protected view({ results, next }: { results: any[]; next: boolean }) {
        const kind = kindFor(this.kind)!;

        const facets = kind.polymorphic
            ? [...new Set(results.map((o) => o.verboseName as string))].sort()
            : [];

        const shown = this.facet ? results.filter((o) => o.verboseName === this.facet) : results;

        return html`<div class="page-head">
                <div>
                    <a class="eyebrow" href=${href("library")}
                        >Library / ${tagLabels[kind.tag] ?? humanize(kind.tag)}</a
                    >
                    <h1>${kind.label}</h1>
                </div>
                <div class="row">
                    <input
                        class="search"
                        type="search"
                        placeholder="Search…"
                        .value=${this.q}
                        @change=${(e: Event) => (this.q = (e.target as HTMLInputElement).value)}
                    />
                    ${
                        kind.create || kind.polymorphic
                            ? html`<button class="primary" @click=${() => startCreate(kind)}>
                                  New
                              </button>`
                            : nothing
                    }
                </div>
            </div>
            ${
                facets.length > 1
                    ? html`<div class="row" style="margin-bottom:14px">
                          ${facets.map(
                              (f) =>
                                  html`<button
                                      class="chip"
                                      aria-pressed=${this.facet === f}
                                      @click=${() => (this.facet = this.facet === f ? undefined : f)}
                                  >
                                      ${f}
                                  </button>`,
                          )}
                      </div>`
                    : nothing
            }
            ${
                shown.length
                    ? html`<div class="entities">
                          ${shown.map((o) => {
                              const { id, name } = identify(o);
                              const status = o.isActive ?? o.enabled;

                              return html`<a href=${objectHref(kind, id, o.metaModelName)}>
                                  ${icon(name, o.metaIconUrl ?? o.iconUrl)}
                                  <div class="grow">
                                      <div>${name}</div>
                                      <div class="sub">${summary(kind, o)}</div>
                                  </div>
                                  ${o.managed ? html`<span class="chip info" title=${o.managed}>Managed</span>` : nothing}
                                  ${status === false ? html`<span class="chip">Disabled</span>` : nothing}
                              </a>`;
                          })}
                      </div>`
                    : empty(this.q ? "Nothing matches." : `No ${kind.label} yet.`)
            }
            ${next ? html`<p><button @click=${this.more}>Load more</button></p>` : nothing}`;
    }
}

@customElement("ak-next-object")
export class ObjectPage extends View<{ kind: Kind; object: any }> {
    @property() kind = "";
    @property() objectId = "";
    protected reloadOn = ["kind", "objectId"];

    protected load = async () => {
        let kind = kindFor(this.kind)!;
        let object = await call(kind.retrieve!, idParams(kind, this.objectId));

        if (kind.polymorphic) {
            const concrete = kindForMeta(object.metaModelName);

            if (concrete?.retrieve) {
                kind = concrete;
                object = await call(kind.retrieve!, idParams(kind, this.objectId));
            }
        }

        return { kind, object };
    };

    protected view({ kind, object }: { kind: Kind; object: any }) {
        const { id, name } = identify(object);
        const pbm = object.pbmUuid ?? object.policybindingmodelPtrId;

        return html`<div class="page-head">
                <div class="row" style="gap:14px">
                    ${icon(name, object.metaIconUrl ?? object.iconUrl)}
                    <div>
                        <a class="eyebrow" href=${href("library", { kind: kind.key })}
                            >${kind.label}</a
                        >
                        <h1>${name}</h1>
                    </div>
                </div>
                <div class="row">
                    ${kind.actions.map(
                        (a) =>
                            html`<button @click=${() => this.act(kind, object, a)}>
                                ${humanize(a.name)}
                            </button>`,
                    )}
                    ${
                        kind.destroy
                            ? html`<button
                                  class="danger"
                                  @click=${async () =>
                                      (await confirmDelete(kind, object)) &&
                                      navigate(href("library", { kind: kind.key }))}
                              >
                                  Delete
                              </button>`
                            : nothing
                    }
                </div>
            </div>
            ${
                object.managed
                    ? html`<p class="chip info" style="margin-bottom:16px">
                          Managed by ${object.managed} — edits may be overwritten when the blueprint
                          is reapplied.
                      </p>`
                    : nothing
            }
            <div class="cols">
                <div class="stack">
                    <section class="card">
                        <ak-next-properties
                            .kind=${kind}
                            .object=${object}
                            .only=${undefined}
                            .skip=${[]}
                        ></ak-next-properties>
                        ${
                            kind.patch && (object.name !== undefined || object.slug !== undefined)
                                ? html`<ak-next-properties
                                      .kind=${kind}
                                      .object=${object}
                                      .only=${["name", "slug"].filter((n) => object[n] !== undefined)}
                                      style="display:block;border-top:1px solid var(--line);margin-top:8px"
                                  ></ak-next-properties>`
                                : nothing
                        }
                    </section>
                </div>
                <div class="stack">
                    <section class="card">
                        <h2>Connections</h2>
                        <ak-next-connections .kind=${kind} .object=${object}></ak-next-connections>
                    </section>
                    ${
                        pbm
                            ? html`<section class="card">
                                  <h2>Gates</h2>
                                  <ak-next-gates
                                      target=${pbm}
                                      mode=${object.policyEngineMode}
                                  ></ak-next-gates>
                              </section>`
                            : nothing
                    }
                    <section class="card">
                        <h2>Activity</h2>
                        <ak-next-activity pk=${id} limit="10"></ak-next-activity>
                    </section>
                </div>
            </div>`;
    }

    private async act(kind: Kind, object: any, a: Kind["actions"][number]) {
        const params = idParams(kind, identify(object).id);

        const result = await sheet<any>(
            humanize(a.name),
            a.body
                ? html`<ak-next-create
                      .kind=${kind}
                      op=${a.op}
                      .params=${params}
                      verb=${humanize(a.name)}
                  ></ak-next-create>`
                : html`<p>Run <b>${a.name}</b> on ${identify(object).name}?</p>
                      <span
                          ><button
                              class="primary"
                              @click=${(e: Event) =>
                                  call(a.op, params).then((r) =>
                                      e.target!.dispatchEvent(
                                          new CustomEvent("created", {
                                              detail: r ?? {},
                                              bubbles: true,
                                          }),
                                      ),
                                  )}
                          >
                              ${humanize(a.name)}
                          </button></span
                      >`,
        );

        if (result === undefined) return;

        if (result && Object.keys(result).length)
            sheet("Result", html`<pre>${JSON.stringify(result, null, 2)}</pre>`);
        else toast(`${humanize(a.name)} done`);

        this.reload();
    }
}
