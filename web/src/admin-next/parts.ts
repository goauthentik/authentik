/**
 * Building blocks shared by every object page: a schema-driven field editor,
 * a reference picker, access gates (policy bindings), the activity timeline,
 * and the connections graph.
 */

import {
    bodySchema,
    call,
    camel,
    events,
    explain,
    identify,
    idParams,
    Kind,
    kindForModel,
    opBody,
    policies,
    refKind,
    resolveProp,
    SchemaProp,
    schemaOf,
} from "./api.js";
import { ago, attempt, confirmDialog, empty, humanize, objectHref, View } from "./ui.js";

import type { Event as AkEvent, PolicyBinding, PolicyEngineMode, UsedBy } from "@goauthentik/api";

import { html, LitElement, nothing, TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";

//#region Values

/** Is this field a reference to another object (single or many)? */
export function refOf(name: string, p: SchemaProp): { kind: Kind; many: boolean } | undefined {
    const kind = refKind(name);

    if (!kind) return undefined;
    const r = resolveProp(p);

    if (r.type === "object" || r.enum) return undefined;

    return { kind, many: r.type === "array" };
}

/** Render a stored value for reading. */
export function display(
    name: string,
    p: SchemaProp,
    value: unknown,
    obj?: any,
): TemplateResult | string {
    if (value === undefined || value === null || value === "")
        return html`<span class="muted">—</span>`;

    const ref = refOf(name, p);

    if (ref) {
        // Serializers often ship a sibling `<name>_obj` with the resolved object(s).
        const resolved = obj?.[`${camel(name)}Obj`];
        const ids = (Array.isArray(value) ? value : [value]).map(String);

        const named = new Map<string, any>(
            (Array.isArray(resolved) ? resolved : resolved ? [resolved] : []).map((o: any) => [
                identify(o).id,
                o,
            ]),
        );

        return html`<span class="row"
            >${ids.map((id) => {
                const o = named.get(id);

                return html`<a class="chip" href=${objectHref(ref.kind, id, o?.metaModelName)}
                    >${o ? identify(o).name : html`<ak-next-ref-name .kind=${ref.kind} id=${id}></ak-next-ref-name>`}</a
                >`;
            })}</span
        >`;
    }

    if (typeof value === "boolean")
        return html`<span class="chip ${value ? "good" : ""}">${value ? "Yes" : "No"}</span>`;

    if (value instanceof Date)
        return html`<span title=${value.toLocaleString()}>${ago(value)}</span>`;

    if (typeof value === "object") {
        if (Array.isArray(value) && value.every((v) => typeof v !== "object"))
            return html`<span class="row"
                >${value.map((v) => html`<span class="chip">${v}</span>`)}</span
            >`;

        return html`<pre>${JSON.stringify(value, null, 2)}</pre>`;
    }

    const s = String(value);

    if (s.includes("\n")) return html`<pre>${s}</pre>`;

    return s;
}

/** Lazily resolves a reference id to a name. */
@customElement("ak-next-ref-name")
export class RefName extends View<string> {
    @property({ attribute: false }) kind!: Kind;
    @property() id = "";
    protected load = async () =>
        identify(await call(this.kind.retrieve!, idParams(this.kind, this.id))).name;
    protected render() {
        return this.data ?? this.id;
    }
    protected view(name: string) {
        return name;
    }
}

//#endregion

//#region Inputs

/** Picker for objects of another kind; search-as-you-type. */
@customElement("ak-next-ref")
export class RefPicker extends LitElement {
    @property({ attribute: false }) kind!: Kind;
    @property({ attribute: false }) value: unknown;
    @property({ type: Boolean }) many = false;
    @state() private options: any[] = [];
    @state() private names = new Map<string, string>();

    createRenderRoot() {
        return this;
    }

    connectedCallback() {
        super.connectedCallback();
        this.search("");
    }

    private async search(q: string) {
        const res = await call(this.kind.list!, { search: q, page_size: 20 });
        this.options = res.results;

        for (const o of this.options) this.names.set(identify(o).id, identify(o).name);
        this.requestUpdate();
    }

    private get ids(): string[] {
        const v = this.value;

        return v === null || v === undefined || v === ""
            ? []
            : (Array.isArray(v) ? v : [v]).map(String);
    }

    private set(id: string | null) {
        const original = this.options.find((o) => identify(o).id === id);
        const typed = original ? (original.pk ?? id) : id;

        if (this.many) {
            const cur = (Array.isArray(this.value) ? this.value : []) as unknown[];
            this.value = cur.map(String).includes(String(id)) ? cur : [...cur, typed];
        } else this.value = typed;

        this.dispatchEvent(new Event("change", { bubbles: true }));
    }

    private removeId(id: string) {
        this.value = this.many ? (this.value as unknown[]).filter((v) => String(v) !== id) : null;
        this.dispatchEvent(new Event("change", { bubbles: true }));
    }

    render() {
        return html`<div class="stack" style="gap:6px">
            ${
                this.ids.length
                    ? html`<span class="row"
                          >${this.ids.map(
                              (id) =>
                                  html`<span class="chip"
                                      >${
                                          this.names.get(id) ??
                                          html`<ak-next-ref-name
                                              .kind=${this.kind}
                                              id=${id}
                                          ></ak-next-ref-name>`
                                      }
                                      <button
                                          type="button"
                                          class="ghost"
                                          style="padding:0"
                                          aria-label="Remove"
                                          @click=${() => this.removeId(id)}
                                      >
                                          ×
                                      </button></span
                                  >`,
                          )}</span
                      >`
                    : nothing
            }
            ${
                this.many || !this.ids.length
                    ? html`<input
                              type="search"
                              list="ref-${this.kind.key}"
                              placeholder="Search ${this.kind.label}…"
                              @input=${(e: InputEvent) => {
                                  const v = (e.target as HTMLInputElement).value;
                                  const hit = this.options.find((o) => identify(o).name === v);

                                  if (hit) {
                                      this.set(identify(hit).id);
                                      (e.target as HTMLInputElement).value = "";
                                  } else this.search(v);
                              }}
                          />
                          <datalist id="ref-${this.kind.key}">
                              ${this.options.map((o) => html`<option value=${identify(o).name}></option>`)}
                          </datalist>`
                    : nothing
            }
        </div>`;
    }
}

/** Input for one schema property; emits `change` with `.value` set. */
export function input(
    name: string,
    p: SchemaProp,
    value: unknown,
    onChange: (v: unknown) => void,
): TemplateResult {
    const ref = refOf(name, p);
    const r = resolveProp(p);

    if (ref)
        return html`<ak-next-ref
            .kind=${ref.kind}
            .value=${value}
            ?many=${ref.many}
            @change=${(e: Event) => onChange((e.target as RefPicker).value)}
        ></ak-next-ref>`;

    if (r.enum)
        return html`<select
            @change=${(e: Event) => onChange((e.target as HTMLSelectElement).value || null)}
        >
            ${r.nullable || p.nullable ? html`<option value="">—</option>` : nothing}
            ${r.enum
                .filter((v) => v !== null && v !== "11184809")
                .map(
                    (v) =>
                        html`<option value=${v} ?selected=${v === value}>
                            ${humanize(String(v))}
                        </option>`,
                )}
        </select>`;

    if (r.type === "boolean")
        return html`<label class="row"
            ><input
                type="checkbox"
                .checked=${!!value}
                @change=${(e: Event) => onChange((e.target as HTMLInputElement).checked)}
            />
            ${humanize(name)}</label
        >`;

    if (r.type === "integer" || r.type === "number")
        return html`<input
            type="number"
            .value=${value ?? ""}
            @input=${(e: Event) => {
                const v = (e.target as HTMLInputElement).value;
                onChange(v === "" ? null : Number(v));
            }}
        />`;

    if (r.type === "object" || r.type === "array" || r.additionalProperties)
        return html`<textarea
            .value=${value === undefined ? "" : JSON.stringify(value, null, 2)}
            @input=${(e: Event) => {
                try {
                    onChange(JSON.parse((e.target as HTMLTextAreaElement).value || "null"));
                } catch {
                    // keep the last valid value until the JSON parses
                }
            }}
        ></textarea>`;

    if (r.format === "date-time")
        return html`<input
            type="datetime-local"
            .value=${value instanceof Date ? value.toISOString().slice(0, 16) : ""}
            @input=${(e: Event) => {
                const v = (e.target as HTMLInputElement).value;
                onChange(v ? new Date(v) : null);
            }}
        />`;

    const long =
        /expression|template|description|css|cert|key_data|script/.test(name) && !r.maxLength;

    const type =
        r.writeOnly || /password|secret/.test(name)
            ? "password"
            : r.format === "uri"
              ? "url"
              : "text";

    return long
        ? html`<textarea
              .value=${(value as string) ?? ""}
              @input=${(e: Event) => onChange((e.target as HTMLTextAreaElement).value)}
          ></textarea>`
        : html`<input
              type=${type}
              .value=${(value as string) ?? ""}
              @input=${(e: Event) => onChange((e.target as HTMLInputElement).value)}
          />`;
}

//#endregion

//#region Inline-editable properties

/**
 * Properties of an object as a readable list; click any value to edit it in
 * place. Each edit is its own PATCH, so there is no "edit form" to open.
 */
@customElement("ak-next-properties")
export class Properties extends LitElement {
    @property({ attribute: false }) kind!: Kind;
    @property({ attribute: false }) object!: any;
    /** Restrict to these fields (in this order). */
    @property({ attribute: false }) only?: string[];
    /** Hide these fields. */
    @property({ attribute: false }) skip: string[] = [];
    @state() private editing?: string;
    @state() private draft: unknown;
    @state() private error?: string;

    createRenderRoot() {
        return this;
    }

    private async save(name: string) {
        try {
            const updated = await call(
                this.kind.patch!,
                idParams(this.kind, identify(this.object).id),
                { [camel(name)]: this.draft },
            );

            this.object = updated;
            this.editing = undefined;
            this.dispatchEvent(new CustomEvent("updated", { detail: updated, bubbles: true }));
        } catch (e) {
            const x = await explain(e);
            this.error = x.fields[name] ?? x.message;
        }
    }

    render() {
        const writable = this.kind.patch ? (bodySchema(this.kind, "patch")?.properties ?? {}) : {};
        const readable = schemaOf(this.kind.model)?.properties ?? {};

        const names = (
            this.only ??
            [...new Set([...Object.keys(writable), ...Object.keys(readable)])].filter(
                (n) =>
                    !n.endsWith("_obj") &&
                    !/^(pk|component|meta_model_name|verbose_name|verbose_name_plural|name|username|slug)$/.test(
                        n,
                    ),
            )
        ).filter((n) => !this.skip.includes(n) && (writable[n] || readable[n]));

        return html`${names.map((n) => {
            const p = writable[n] ?? readable[n];
            const canEdit = !!writable[n] && !resolveProp(p).readOnly;
            const value = this.object[camel(n)];

            if (resolveProp(p).writeOnly && this.editing !== n)
                return html`<div class="field">
                    <div class="label">${humanize(n)}</div>
                    <div class="value editable" @click=${() => this.edit(n, undefined)}>
                        <span class="muted">Set a new value…</span>
                    </div>
                </div>`;

            return html`<div class="field">
                <div class="label">
                    ${humanize(n)}${p.description ? html`<small>${p.description}</small>` : nothing}
                </div>
                ${
                    this.editing === n
                        ? html`<form
                              class="stack"
                              style="gap:6px"
                              @submit=${(e: SubmitEvent) => {
                                  e.preventDefault();
                                  this.save(n);
                              }}
                              @keydown=${(e: KeyboardEvent) => e.key === "Escape" && (this.editing = undefined)}
                          >
                              ${input(n, p, this.draft, (v) => (this.draft = v))}
                              ${this.error ? html`<span class="field-error">${this.error}</span>` : nothing}
                              <span class="row">
                                  <button class="primary">Save</button>
                                  <button type="button" @click=${() => (this.editing = undefined)}>
                                      Cancel
                                  </button>
                              </span>
                          </form>`
                        : html`<div
                              class="value ${canEdit ? "editable" : ""}"
                              title=${canEdit ? "Click to edit" : ""}
                              @click=${(e: MouseEvent) =>
                                  canEdit &&
                                  !(e.target as HTMLElement).closest("a") &&
                                  this.edit(n, value)}
                          >
                              ${display(n, p, value, this.object)}
                          </div>`
                }
            </div>`;
        })}`;
    }

    private edit(name: string, value: unknown) {
        this.editing = name;
        this.draft = value;
        this.error = undefined;
    }
}

/** Full create form for a kind, from its request schema. Required fields first. */
@customElement("ak-next-create")
export class CreateForm extends LitElement {
    @property({ attribute: false }) kind!: Kind;
    @property({ attribute: false }) initial: Record<string, unknown> = {};
    /** Run this operation instead of the kind's create (for object actions). */
    @property() op?: string;
    @property({ attribute: false }) params: Record<string, unknown> = {};
    @property() verb?: string;
    @state() private values: Record<string, unknown> = {};
    @state() private errors: Record<string, string> = {};
    @state() private message?: string;
    @state() private showOptional = false;

    createRenderRoot() {
        return this;
    }

    connectedCallback() {
        super.connectedCallback();
        this.values = { ...this.initial };
    }

    private async submit(e: SubmitEvent) {
        e.preventDefault();
        const body: Record<string, unknown> = {};

        for (const [k, v] of Object.entries(this.values)) body[camel(k)] = v;

        try {
            const created = await call(this.op ?? this.kind.create!, this.params, body);
            this.dispatchEvent(new CustomEvent("created", { detail: created, bubbles: true }));
        } catch (err) {
            const x = await explain(err);
            this.errors = x.fields;
            this.message = x.message;
        }
    }

    render() {
        const schema = this.op ? opBody(this.op) : bodySchema(this.kind, "create");

        const props = Object.entries(schema?.properties ?? {}).filter(
            ([, p]) => !resolveProp(p).readOnly,
        );

        const required = new Set(schema?.required ?? []);

        const row = ([n, p]: [string, SchemaProp]) =>
            html`<div class="field">
                <div class="label">
                    ${humanize(n)}${required.has(n) ? html` <span style="color:var(--accent)">*</span>` : nothing}
                    ${p.description ? html`<small>${p.description}</small>` : nothing}
                </div>
                <div class="value">
                    ${input(n, p, this.values[n] ?? p.default, (v) => (this.values = { ...this.values, [n]: v }))}
                    ${this.errors[n] ? html`<div class="field-error">${this.errors[n]}</div>` : nothing}
                </div>
            </div>`;

        const optional = props.filter(([n]) => !required.has(n));

        return html`<form class="stack" @submit=${this.submit}>
            ${this.message ? html`<div class="error">${this.message}</div>` : nothing}
            <div>${props.filter(([n]) => required.has(n)).map(row)}</div>
            ${
                optional.length
                    ? html`<button
                          type="button"
                          class="ghost"
                          @click=${() => (this.showOptional = !this.showOptional)}
                      >
                          ${this.showOptional ? "Hide" : "Show"} ${optional.length} optional
                          settings
                      </button>`
                    : nothing
            }
            ${this.showOptional ? html`<div>${optional.map(row)}</div>` : nothing}
            <div class="row">
                <button class="primary">${this.verb ?? `Create ${this.kind.label}`}</button>
            </div>
        </form>`;
    }
}

//#endregion

//#region Access gates (policy bindings)

const engineSentence = (mode?: PolicyEngineMode) =>
    mode === "all" ? "Every gate below must pass." : "At least one gate below must pass.";

/**
 * Policy bindings rendered as gates in front of an object, phrased as the
 * question they answer rather than a list of rows.
 */
@customElement("ak-next-gates")
export class Gates extends View<PolicyBinding[]> {
    @property() target = "";
    @property() mode?: PolicyEngineMode;
    @state() private adding?: "policy" | "group" | "user";
    protected reloadOn = ["target"];

    protected load = async () =>
        (
            await policies.policiesBindingsList({
                target: this.target,
                ordering: "order",
                pageSize: 100,
            })
        ).results;

    private async add(value: unknown) {
        const type = this.adding!;
        const order = Math.max(0, ...(this.data ?? []).map((b) => b.order)) + 10;

        if (
            await attempt("Gate added", () =>
                policies.policiesBindingsCreate({
                    policyBindingRequest: {
                        target: this.target,
                        order,
                        enabled: true,
                        [type]: value,
                    },
                }),
            )
        ) {
            this.adding = undefined;
            this.reload();
        }
    }

    protected view(bindings: PolicyBinding[]) {
        return html`<div class="stack">
            <p class="muted" style="margin:0">
                ${bindings.length ? engineSentence(this.mode) : "No gates — anyone who reaches this is let through."}
            </p>
            ${
                bindings.length
                    ? html`<div class="entities">${bindings.map((b) => this.gate(b))}</div>`
                    : nothing
            }
            ${
                this.adding
                    ? html`<div class="card stack">
                          <span class="eyebrow">Add ${this.adding} gate</span>
                          <ak-next-ref
                              .kind=${refKind(this.adding)!}
                              @change=${(e: Event) => this.add((e.target as RefPicker).value)}
                          ></ak-next-ref>
                          <span
                              ><button @click=${() => (this.adding = undefined)}>
                                  Cancel
                              </button></span
                          >
                      </div>`
                    : html`<div class="row">
                          <button @click=${() => (this.adding = "policy")}>+ Policy</button>
                          <button @click=${() => (this.adding = "group")}>+ Group</button>
                          <button @click=${() => (this.adding = "user")}>+ User</button>
                      </div>`
            }
        </div>`;
    }

    private gate(b: PolicyBinding) {
        const [what, link] = b.policyObj
            ? [
                  html`passes <b>${b.policyObj.name}</b>
                      <span class="chip">${b.policyObj.verboseName}</span>`,
                  objectHref("policies/all", b.policyObj.pk, b.policyObj.metaModelName),
              ]
            : b.groupObj
              ? [
                    html`is a member of <b>${b.groupObj.name}</b>`,
                    objectHref("core/groups", b.groupObj.pk),
                ]
              : [
                    html`is <b>${b.userObj?.username}</b>`,
                    objectHref("core/users", String(b.userObj?.pk)),
                ];

        return html`<div style="opacity:${b.enabled ? 1 : 0.5}">
            <span class="dot ${b.enabled ? (b.negate ? "warn" : "good") : ""}"></span>
            <a class="grow" href=${link}>
                ${b.negate ? "Unless" : "If"} the request ${what}
                <div class="sub">
                    ${b.enabled ? "" : "Disabled · "}order ${b.order} · timeout ${b.timeout}s · on
                    error ${b.failureResult ? "pass" : "fail"}${b.dryRun ? " · dry run" : ""}
                </div>
            </a>
            <button
                class="ghost"
                @click=${() =>
                    attempt(b.enabled ? "Gate disabled" : "Gate enabled", () =>
                        policies.policiesBindingsPartialUpdate({
                            policyBindingUuid: b.pk,
                            patchedPolicyBindingRequest: { enabled: !b.enabled },
                        }),
                    ).then(() => this.reload())}
            >
                ${b.enabled ? "Disable" : "Enable"}
            </button>
            <button
                class="ghost"
                @click=${() =>
                    attempt(b.negate ? "Gate no longer inverted" : "Gate inverted", () =>
                        policies.policiesBindingsPartialUpdate({
                            policyBindingUuid: b.pk,
                            patchedPolicyBindingRequest: { negate: !b.negate },
                        }),
                    ).then(() => this.reload())}
            >
                Invert
            </button>
            <button
                class="ghost danger"
                aria-label="Remove gate"
                @click=${async () =>
                    (await confirmDialog(
                        "Remove this gate?",
                        "The object will no longer check it.",
                        "Remove",
                    )) &&
                    attempt("Gate removed", () =>
                        policies.policiesBindingsDestroy({ policyBindingUuid: b.pk }),
                    ).then(() => this.reload())}
            >
                ×
            </button>
        </div>`;
    }
}

//#endregion

//#region Activity

export function describeEvent(e: AkEvent): TemplateResult {
    const ctx = e.context as Record<string, any>;
    const model = ctx.model as { name?: string; model_name?: string; pk?: string } | undefined;

    const who = e.user?.username
        ? html`<b>${e.user.username}</b>`
        : html`<span class="muted">Someone</span>`;

    const target = model?.name
        ? html` <a
              class="link"
              href=${objectHref(kindForModel(model.model_name ?? ""), String(model.pk))}
              >${model.name}</a
          >`
        : ctx.authorized_application?.name
          ? html` <b>${ctx.authorized_application.name}</b>`
          : nothing;

    return html`${who} ·
    ${humanize(e.action)}${target}${
        ctx.message ? html` <span class="muted">— ${ctx.message}</span>` : nothing
    }`;
}

const severity = (e: AkEvent) =>
    /fail|denied|error|exception/.test(e.action)
        ? "bad"
        : /delete|impersonat|suspicious/.test(e.action)
          ? "warn"
          : "good";

export function timeline(list: AkEvent[]): TemplateResult {
    if (!list.length) return empty("Nothing has happened here yet.");

    const fmtDay = new Intl.DateTimeFormat(undefined, {
        weekday: "long",
        month: "short",
        day: "numeric",
    });

    const fmtTime = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
    let day = "";

    return html`<div class="timeline">
        ${list.map((e) => {
            const d = fmtDay.format(e.created);
            const head = d !== day ? html`<div class="day eyebrow">${d}</div>` : nothing;
            day = d;

            return html`${head}
                <div class="ev">
                    <time datetime=${e.created.toISOString()}>${fmtTime.format(e.created)}</time>
                    <span class="dot ${severity(e)}"></span>
                    <details>
                        <summary>
                            ${describeEvent(e)}
                            <span class="muted" style="font-size:12px"> · ${e.clientIp ?? ""}</span>
                        </summary>
                        <pre>${JSON.stringify(e.context, null, 2)}</pre>
                    </details>
                </div>`;
        })}
    </div>`;
}

/** Recent events that mention an object. */
@customElement("ak-next-activity")
export class Activity extends View<AkEvent[]> {
    @property() pk = "";
    @property({ type: Number }) limit = 15;
    protected reloadOn = ["pk"];
    protected load = async () =>
        (
            await events.eventsEventsList({
                contextModelPk: this.pk,
                ordering: "-created",
                pageSize: this.limit,
            })
        ).results;
    protected view(list: AkEvent[]) {
        return timeline(list);
    }
}

//#endregion

//#region Connections

/**
 * Everything an object points at and everything that points at it, as a
 * two-sided map. The right side is what a delete would touch.
 */
@customElement("ak-next-connections")
export class Connections extends View<UsedBy[]> {
    @property({ attribute: false }) kind!: Kind;
    @property({ attribute: false }) object!: any;

    protected load = async (): Promise<UsedBy[]> =>
        this.kind.usedBy
            ? call(this.kind.usedBy, idParams(this.kind, identify(this.object).id))
            : [];

    protected view(usedBy: UsedBy[]) {
        const props = schemaOf(this.kind.model)?.properties ?? {};

        const outgoing = Object.entries(props).filter(
            ([n, p]) =>
                refOf(n, p) && this.object[camel(n)] != null && `${this.object[camel(n)]}` !== "",
        );

        return html`<div class="cols" style="grid-template-columns:1fr 1fr">
            <div class="stack">
                <span class="eyebrow">Uses</span>
                ${
                    outgoing.length
                        ? outgoing.map(
                              ([n, p]) =>
                                  html`<div>
                                      <div class="muted" style="font-size:12.5px">
                                          ${humanize(n)}
                                      </div>
                                      ${display(n, p, this.object[camel(n)], this.object)}
                                  </div>`,
                          )
                        : html`<span class="muted">Nothing.</span>`
                }
            </div>
            <div class="stack">
                <span class="eyebrow">Used by</span>
                ${
                    usedBy.length
                        ? html`<div class="row">
                              ${usedBy.map(
                                  (u) =>
                                      html`<a
                                          class="chip ${u.action === "cascade" ? "bad" : u.action === "set_null" ? "warn" : ""}"
                                          href=${objectHref(kindForModel(u.modelName), u.pk)}
                                          title="On delete: ${humanize(u.action)}"
                                          >${humanize(u.modelName)}: ${u.name}</a
                                      >`,
                              )}
                          </div>`
                        : html`<span class="muted">Nothing depends on this.</span>`
                }
            </div>
        </div>`;
    }
}

/** Ask for confirmation showing exactly what a delete cascades into. */
export async function confirmDelete(kind: Kind, obj: any): Promise<boolean> {
    const { id, name } = identify(obj);
    const usedBy: UsedBy[] = kind.usedBy ? await call(kind.usedBy, idParams(kind, id)) : [];
    const cascade = usedBy.filter((u) => u.action === "cascade");
    const detach = usedBy.filter((u) => u.action === "set_null" || u.action === "set_default");

    const ok = await confirmDialog(
        `Delete ${name}?`,
        html`${
            cascade.length
                ? html`<p>These will be <b>deleted with it</b>:</p>
                      <div class="row">
                          ${cascade.map((u) => html`<span class="chip bad">${humanize(u.modelName)}: ${u.name}</span>`)}
                      </div>`
                : html`<p class="muted">Nothing else will be deleted.</p>`
        }
        ${
            detach.length
                ? html`<p>These will <b>lose their reference</b>:</p>
                      <div class="row">
                          ${detach.map((u) => html`<span class="chip warn">${humanize(u.modelName)}: ${u.name}</span>`)}
                      </div>`
                : nothing
        }`,
        "Delete",
    );

    return ok && attempt(`${name} deleted`, () => call(kind.destroy!, idParams(kind, id)));
}

//#endregion
