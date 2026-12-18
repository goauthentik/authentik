/**
 * Entry point for the next-generation admin interface (`/if/admin-next/`).
 *
 * Navigation is built around a handful of spaces plus a command palette that
 * reaches any object or action; everything else is reached by following
 * relationships from object to object.
 */

import "./apps.js";
import "./events.js";
import "./flows.js";
import "./library.js";
import "./parts.js";
import "./people.js";
import "./pulse.js";
import {
    appRoot,
    base,
    call,
    core,
    identify,
    Kind,
    kindFor,
    libraryKinds,
    loadSchema,
} from "./api.js";
import { startCreate } from "./library.js";
import styles from "./styles.css";
import { href, icon, navigate, objectHref } from "./ui.js";

import { ResponseError, type SessionUser } from "@goauthentik/api";

import { html, LitElement, nothing, TemplateResult } from "lit";
import { customElement, query, state } from "lit/decorators.js";

const spaces: [path: string, label: string, glyph: string][] = [
    ["", "Pulse", "◉"],
    ["apps", "Applications", "▦"],
    ["people", "People", "☺"],
    ["flows", "Flows", "⇣"],
    ["events", "Activity", "≋"],
    ["library", "Library", "▤"],
];

/** Kinds the palette searches live, in result order. */
const searchable = [
    "core/applications",
    "core/users",
    "core/groups",
    "flows/instances",
    "providers/all",
    "sources/all",
    "stages/all",
    "policies/all",
    "outposts/instances",
    "crypto/certificatekeypairs",
    "core/brands",
    "rbac/roles",
];

interface Hit {
    label: string | TemplateResult;
    sub?: string;
    run: () => void;
}

@customElement("ak-next")
export class Shell extends LitElement {
    @state() private path = "";
    @state() private params = new URLSearchParams();
    @state() private me?: SessionUser;
    @state() private hits: Hit[] = [];
    @state() private cursor = 0;
    @query("dialog.palette") private palette!: HTMLDialogElement;
    private searchSeq = 0;

    createRenderRoot() {
        return this;
    }

    async connectedCallback() {
        super.connectedCallback();
        window.addEventListener("popstate", () => this.route());

        document.addEventListener("click", (e) => {
            const a = (e.target as HTMLElement).closest("a");

            if (
                !a ||
                a.target ||
                e.metaKey ||
                e.ctrlKey ||
                e.shiftKey ||
                !a.href.startsWith(location.origin + appRoot)
            )
                return;

            e.preventDefault();
            navigate(a.href);
        });

        document.addEventListener("keydown", (e) => {
            const typing = (e.target as HTMLElement).closest("input,textarea,select");

            if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
                e.preventDefault();
                this.openPalette();
            }
        });

        this.route();
    }

    private route() {
        this.path = location.pathname.slice(appRoot.length).replace(/\/$/, "");
        this.params = new URLSearchParams(location.search);

        if (this.palette?.open) this.palette.close();
        window.scrollTo(0, 0);
    }

    //#region Palette

    private openPalette() {
        this.hits = this.staticHits("");
        this.cursor = 0;
        this.palette.showModal();
        const input = this.palette.querySelector("input")!;
        input.value = "";
        input.focus();
    }

    private staticHits(q: string): Hit[] {
        const m = (s: string) => s.toLowerCase().includes(q.toLowerCase());

        const go = spaces
            .filter(([, l]) => m(l))
            .map(([p, l, g]) => ({
                label: html`<span class="icon" style="width:28px;height:28px">${g}</span> ${l}`,
                run: () => navigate(href(p)),
            }));

        if (!q) return go;
        const kinds = libraryKinds().filter((k) => m(k.label));

        return [
            ...go,
            ...kinds
                .filter((k) => k.create || k.polymorphic)
                .slice(0, 4)
                .map((k) => ({
                    label: html`<b>New</b> ${k.label}`,
                    sub: "Create",
                    run: () => startCreate(k),
                })),
            ...kinds.slice(0, 4).map((k) => ({
                label: html`All ${k.label}`,
                sub: "Library",
                run: () => navigate(href("library", { kind: k.key })),
            })),
        ];
    }

    private async search(q: string) {
        const seq = ++this.searchSeq;
        this.hits = this.staticHits(q);
        this.cursor = 0;

        if (q.length < 2) return;
        await new Promise((r) => setTimeout(r, 180));

        if (seq !== this.searchSeq) return;

        const results = await Promise.all(
            searchable
                .map((k) => kindFor(k))
                .filter((k): k is Kind => !!k)
                .map(async (k) => {
                    const r = await call(k.list!, { search: q, page_size: 4 }).catch(() => ({
                        results: [],
                    }));

                    return (r.results as any[]).map((o): Hit => {
                        const { id, name } = identify(o);

                        return {
                            label: html`${
                                o.avatar
                                    ? html`<img
                                          class="avatar"
                                          style="width:28px;height:28px"
                                          src=${o.avatar}
                                          alt=""
                                      />`
                                    : html`<span style="transform:scale(.7)"
                                          >${icon(name, o.metaIconUrl)}</span
                                      >`
                            }
                            ${name}`,
                            sub: o.verboseName ?? k.label,
                            run: () =>
                                navigate(
                                    objectHref(
                                        k,
                                        k.key === "core/applications"
                                            ? o.slug
                                            : k.key === "flows/instances"
                                              ? o.slug
                                              : id,
                                        o.metaModelName,
                                    ),
                                ),
                        };
                    });
                }),
        );

        if (seq !== this.searchSeq) return;
        this.hits = [...results.flat(), ...this.staticHits(q)];
    }

    private paletteKey(e: KeyboardEvent) {
        if (e.key === "ArrowDown") this.cursor = Math.min(this.hits.length - 1, this.cursor + 1);
        else if (e.key === "ArrowUp") this.cursor = Math.max(0, this.cursor - 1);
        else if (e.key === "Enter") {
            this.palette.close();
            this.hits[this.cursor]?.run();
        } else return;

        e.preventDefault();

        this.palette
            .querySelector(`[data-i="${this.cursor}"]`)
            ?.scrollIntoView({ block: "nearest" });
    }

    //#endregion

    private page(): TemplateResult {
        const [space, a, b] = this.path.split("/");
        const p = (k: string) => this.params.get(k) ?? "";

        switch (space) {
            case "":
                return html`<ak-next-pulse></ak-next-pulse>`;
            case "apps":
                return a
                    ? html`<ak-next-app slug=${a}></ak-next-app>`
                    : html`<ak-next-apps></ak-next-apps>`;
            case "people":
                if (a === "users" && b) return html`<ak-next-person userId=${b}></ak-next-person>`;
                if (a === "groups" && b) return html`<ak-next-group groupId=${b}></ak-next-group>`;
                return html`<ak-next-people
                    tab=${a === "groups" ? "groups" : "people"}
                ></ak-next-people>`;
            case "flows":
                return a
                    ? html`<ak-next-flow slug=${a}></ak-next-flow>`
                    : html`<ak-next-flows></ak-next-flows>`;
            case "events":
                return html`<ak-next-events action=${p("action") || nothing}></ak-next-events>`;
            case "library":
                return kindFor(p("kind"))
                    ? html`<ak-next-collection kind=${p("kind")}></ak-next-collection>`
                    : html`<ak-next-library></ak-next-library>`;
            case "object":
                return kindFor(p("kind"))
                    ? html`<ak-next-object kind=${p("kind")} objectId=${p("id")}></ak-next-object>`
                    : html`<p class="error">Unknown kind ${p("kind")}.</p>`;
        }

        return html`<div class="empty">
            Nothing lives at /${this.path}. <a class="link" href=${href("")}>Go home</a>
        </div>`;
    }

    render() {
        const space = this.path.split("/")[0];
        const brand = JSON.parse(document.getElementById("ak-brand")?.textContent ?? "{}");

        return html`<nav class="rail" aria-label="Spaces">
                <a class="brand" href=${href("")}
                    >${brand.branding_logo ? html`<img src=${brand.branding_logo} alt="" />` : nothing}
                    <span>${brand.branding_title ?? "authentik"}</span></a
                >
                <button class="search btn" @click=${this.openPalette}>
                    Search or jump… <kbd class="muted">⌘K</kbd>
                </button>
                ${spaces.map(
                    ([p, l, g]) =>
                        html`<a href=${href(p)} aria-current=${space === p ? "page" : nothing}
                            ><span aria-hidden="true">${g}</span> ${l}</a
                        >`,
                )}
                <span class="spacer"></span>
                <a href=${`${base}if/user/`}>↩ User interface</a>
                <a href=${`${base}if/admin/`}>Classic admin</a>
                ${
                    this.me
                        ? html`<a href=${href(`people/users/${this.me.user.pk}`)}
                              ><img
                                  class="avatar"
                                  style="width:22px;height:22px"
                                  src=${this.me.user.avatar}
                                  alt=""
                              />
                              ${this.me.user.username}</a
                          >`
                        : nothing
                }
                <a href=${`${base}flows/-/default/invalidation/`}>Sign out</a>
            </nav>
            <main id="main">${this.page()}</main>
            <dialog
                class="palette"
                aria-label="Search"
                @keydown=${this.paletteKey}
                @click=${(e: MouseEvent) => e.target === this.palette && this.palette.close()}
            >
                <input
                    type="search"
                    placeholder="Search people, apps, flows, anything…"
                    aria-label="Search"
                    @input=${(e: Event) => this.search((e.target as HTMLInputElement).value)}
                />
                <ul role="listbox">
                    ${this.hits.map(
                        (h, i) =>
                            html`<li>
                                <a
                                    href="#"
                                    data-i=${i}
                                    role="option"
                                    aria-selected=${i === this.cursor}
                                    @mouseenter=${() => (this.cursor = i)}
                                    @click=${(e: Event) => {
                                        e.preventDefault();
                                        this.palette.close();
                                        h.run();
                                    }}
                                >
                                    <span class="row grow" style="flex:1">${h.label}</span>
                                    ${h.sub ? html`<span class="muted" style="font-size:12px">${h.sub}</span>` : nothing}
                                </a>
                            </li>`,
                    )}
                </ul>
            </dialog>`;
    }

    setMe(me: SessionUser) {
        this.me = me;
    }
}

async function boot() {
    const style = document.createElement("style");
    style.textContent = String(styles);
    document.head.append(style);
    let me: SessionUser;

    try {
        me = await core.coreUsersMeRetrieve();
    } catch (e) {
        if (e instanceof ResponseError && e.response.status === 403) {
            location.assign(
                `${base}flows/-/default/authentication/?next=${encodeURIComponent(location.pathname + location.search)}`,
            );

            return;
        }

        throw e;
    }

    if (!me.user.isSuperuser && !me.user.systemPermissions?.length) {
        document.body.textContent = "You don't have access to the admin interface.";

        return;
    }

    await loadSchema();
    const shell = document.createElement("ak-next") as Shell;
    shell.setMe(me);
    document.body.replaceChildren(shell);
}

boot();
