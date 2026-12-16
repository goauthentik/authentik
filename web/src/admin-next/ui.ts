import { appRoot, explain, Kind, kindForMeta, kinds } from "./api.js";

import { html, LitElement, nothing, render, TemplateResult } from "lit";
import { state } from "lit/decorators.js";

/**
 * Light-DOM base: one global stylesheet, no per-component styles.
 *
 * Subclasses implement `load()`; it re-runs whenever a reactive property
 * listed in `reloadOn` changes, or when `reload()` is called.
 */
export abstract class View<T = unknown> extends LitElement {
    @state() protected data?: T;
    @state() protected failure?: string;

    protected reloadOn: string[] = [];

    createRenderRoot() {
        return this;
    }

    protected load?(): Promise<T>;

    async reload() {
        if (!this.load) return;

        try {
            this.failure = undefined;
            this.data = await this.load();
        } catch (e) {
            this.failure = (await explain(e)).message;
        }
    }

    connectedCallback() {
        super.connectedCallback();
        this.reload();
    }

    protected willUpdate(changed: Map<PropertyKey, unknown>) {
        if (this.hasUpdated && this.reloadOn.some((k) => changed.has(k))) {
            this.data = undefined;
            this.reload();
        }
    }

    protected render(): unknown {
        if (this.failure) return html`<div class="error">${this.failure}</div>`;

        if (this.data === undefined) return html`<p class="muted">Loading…</p>`;

        return this.view(this.data);
    }

    protected abstract view(data: T): unknown;
}

//#region Navigation

export const href = (path: string, query?: Record<string, string | undefined>) => {
    const q = new URLSearchParams(
        Object.entries(query ?? {}).filter((e): e is [string, string] => !!e[1]),
    ).toString();

    return `${appRoot}${path}${q ? `?${q}` : ""}`;
};

export const navigate = (url: string) => {
    history.pushState(null, "", url);
    window.dispatchEvent(new PopStateEvent("popstate"));
};

/** Link to the best page for an object: a purpose-built view if one exists. */
export function objectHref(
    kind: Kind | string | undefined,
    id: string,
    metaModelName?: string,
): string {
    let k = typeof kind === "string" ? kinds.get(kind) : kind;

    if (k?.polymorphic) k = kindForMeta(metaModelName) ?? k;

    switch (k?.key) {
        case "core/users":
            return href(`people/users/${id}`);
        case "core/groups":
            return href(`people/groups/${id}`);
        case "core/applications":
            return href(`apps/${id}`);
        case "flows/instances":
            return href(`flows/${id}`);
    }

    return k ? href("object", { kind: k.key, id }) : "#";
}

//#endregion

//#region Formatting

const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

export function ago(d?: Date | null): string {
    if (!d) return "never";
    const s = (d.getTime() - Date.now()) / 1000;

    const units: [Intl.RelativeTimeFormatUnit, number][] = [
        ["year", 31536000],
        ["month", 2592000],
        ["day", 86400],
        ["hour", 3600],
        ["minute", 60],
    ];

    for (const [u, n] of units) if (Math.abs(s) >= n) return rtf.format(Math.round(s / n), u);

    return rtf.format(Math.round(s), "second");
}

export const initials = (s: string) =>
    s
        .split(/[\s._-]+/)
        .slice(0, 2)
        .map((w) => w[0]?.toUpperCase() ?? "")
        .join("");

export const humanize = (s: string) =>
    s
        .replace(/_/g, " ")
        .replace(/([a-z])([A-Z])/g, "$1 $2")
        .replace(/^./, (c) => c.toUpperCase());

export function icon(name: string, url?: string | null): TemplateResult {
    return html`<span class="icon"
        >${url ? html`<img src=${url} alt="" loading="lazy" />` : initials(name)}</span
    >`;
}

//#endregion

//#region Feedback

export function toast(message: string, kind: "good" | "bad" = "good") {
    const el = document.createElement("div");
    el.className = `toast card chip ${kind}`;
    el.setAttribute("role", "status");
    el.textContent = message;
    document.body.append(el);
    setTimeout(() => el.remove(), 4000);
}

/** Run an action, toasting success or the API's explanation of failure. */
export async function attempt(label: string, fn: () => Promise<unknown>): Promise<boolean> {
    try {
        await fn();
        toast(label);

        return true;
    } catch (e) {
        toast((await explain(e)).message, "bad");

        return false;
    }
}

/** Promise-based confirm dialog that can show what an action will affect. */
export function confirmDialog(
    title: string,
    body: TemplateResult | string,
    verb = "Confirm",
): Promise<boolean> {
    return new Promise((resolve) => {
        const d = document.createElement("dialog");
        document.body.append(d);

        render(
            html`<form method="dialog">
                <div class="body stack">
                    <h2>${title}</h2>
                    ${body}
                </div>
                <div class="foot">
                    <button value="no">Cancel</button>
                    <button value="yes" class="primary">${verb}</button>
                </div>
            </form>`,
            d,
        );

        d.addEventListener("close", () => {
            resolve(d.returnValue === "yes");
            d.remove();
        });

        d.showModal();
    });
}

export const empty = (text: string, action?: TemplateResult) =>
    html`<div class="empty">
        ${text}${action ? html`<div style="margin-top:10px">${action}</div>` : nothing}
    </div>`;

//#endregion

/**
 * Show content in a modal; resolves with the detail of the first `created`
 * event it emits, or undefined when dismissed.
 */
export function sheet<T = unknown>(title: string, content: TemplateResult): Promise<T | undefined> {
    return new Promise((resolve) => {
        const d = document.createElement("dialog");
        document.body.append(d);

        render(
            html`<div class="body stack">
                <header class="row" style="justify-content:space-between">
                    <h2>${title}</h2>
                    <button class="ghost" aria-label="Close" @click=${() => d.close()}>×</button>
                </header>
                ${content}
            </div>`,
            d,
        );

        let result: T | undefined;

        d.addEventListener("created", (e) => {
            result = (e as CustomEvent<T>).detail;
            d.close();
        });

        d.addEventListener("close", () => {
            resolve(result);
            d.remove();
        });

        d.showModal();
    });
}
