/**
 * Flows as what they are: ordered pipelines. Flows are grouped into lanes by
 * purpose; a flow page draws its stages top to bottom with the gates in front
 * of each one, and lets you reorder, insert and remove steps in place.
 */

import { base, flows as flowsApi, kindFor } from "./api.js";
import { startCreate } from "./library.js";
import { confirmDelete, RefPicker } from "./parts.js";
import {
    attempt,
    confirmDialog,
    empty,
    href,
    humanize,
    navigate,
    objectHref,
    sheet,
    View,
} from "./ui.js";

import { Flow, FlowDesignationEnum, FlowStageBinding } from "@goauthentik/api";

import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

const purpose: Record<string, string> = {
    authentication: "Signing in",
    authorization: "Consent & authorization",
    enrollment: "Signing up",
    recovery: "Account recovery",
    invalidation: "Signing out",
    stage_configuration: "Setting up a method",
    unenrollment: "Leaving",
};

@customElement("ak-next-flows")
export class Flows extends View<Flow[]> {
    protected load = async () =>
        (await flowsApi.flowsInstancesList({ pageSize: 1000, ordering: "slug" })).results;

    protected view(list: Flow[]) {
        const flowKind = kindFor("flows/instances")!;
        const lanes = Object.values(FlowDesignationEnum).filter((d) => d in purpose);

        return html`<div class="page-head">
                <div>
                    <h1>Flows</h1>
                    <p>
                        Every journey a person can take through authentik, grouped by what it's for.
                    </p>
                </div>
                <button class="primary" @click=${() => startCreate(flowKind)}>New flow</button>
            </div>
            <div class="lanes">
                ${lanes.map((d) => {
                    const inLane = list.filter((f) => f.designation === d);

                    return html`<section class="lane">
                        <header class="row" style="justify-content:space-between">
                            <h3>${purpose[d]}</h3>
                            <button
                                class="ghost"
                                aria-label="New ${purpose[d]} flow"
                                @click=${() => startCreate(flowKind, { designation: d })}
                            >
                                +
                            </button>
                        </header>
                        ${
                            inLane.length
                                ? inLane.map(
                                      (f) =>
                                          html`<a class="card" href=${href(`flows/${f.slug}`)}>
                                              <div><b>${f.name}</b></div>
                                              <div class="muted mono" style="font-size:12px">
                                                  ${f.slug}
                                              </div>
                                              <div class="row" style="margin-top:8px;gap:4px">
                                                  <span class="chip">${f.stages.length} steps</span>
                                                  ${f.policies.length ? html`<span class="chip warn">${f.policies.length} gates</span>` : nothing}
                                                  ${f.authentication !== "none" ? html`<span class="chip info">${humanize(f.authentication ?? "")}</span>` : nothing}
                                              </div>
                                          </a>`,
                                  )
                                : html`<p class="muted" style="margin:0">None</p>`
                        }
                    </section>`;
                })}
            </div>`;
    }
}

@customElement("ak-next-flow")
export class FlowPage extends View<{ flow: Flow; bindings: FlowStageBinding[] }> {
    @property() slug = "";
    @state() private openGates = new Set<string>();
    protected reloadOn = ["slug"];

    protected load = async () => {
        const flow = /^[0-9a-f-]{36}$/.test(this.slug)
            ? (await flowsApi.flowsInstancesList({ flowUuid: this.slug })).results[0]
            : await flowsApi.flowsInstancesRetrieve({ slug: this.slug });

        if (flow.slug !== this.slug) history.replaceState(null, "", href(`flows/${flow.slug}`));

        const bindings = (
            await flowsApi.flowsBindingsList({ target: flow.pk, ordering: "order", pageSize: 100 })
        ).results;

        return { flow, bindings };
    };

    private async move(i: number, dir: -1 | 1) {
        const b = this.data!.bindings;
        const a = b[i];
        const other = b[i + dir];

        // Equal orders would leave the sequence ambiguous, so spread them out first.
        const [oa, ob] =
            a.order === other.order ? [other.order + dir, a.order] : [other.order, a.order];

        await Promise.all([
            flowsApi.flowsBindingsPartialUpdate({
                fsbUuid: a.pk,
                patchedFlowStageBindingRequest: { order: oa },
            }),
            flowsApi.flowsBindingsPartialUpdate({
                fsbUuid: other.pk,
                patchedFlowStageBindingRequest: { order: ob },
            }),
        ]);

        this.reload();
    }

    private async insert(after: number): Promise<void> {
        const { flow, bindings } = this.data!;
        const prev = bindings[after]?.order ?? -10;
        const next = bindings[after + 1]?.order;
        const order = next === undefined ? prev + 10 : Math.floor((prev + next) / 2);

        const stage = await sheet<{ pk: string }>(
            "Add a step",
            html`<p class="muted" style="margin:0">Reuse an existing stage…</p>
                <ak-next-ref
                    .kind=${kindFor("stages/all")!}
                    @change=${(e: Event) =>
                        e.target!.dispatchEvent(
                            new CustomEvent("created", {
                                detail: { pk: (e.target as RefPicker).value },
                                bubbles: true,
                            }),
                        )}
                ></ak-next-ref>
                <p class="muted" style="margin:0">…or build a new one.</p>
                <span
                    ><button
                        @click=${async (e: Event) => {
                            const t = e.target!;
                            const s = await startCreate(kindFor("stages/all")!, {}, false);

                            if (s)
                                t.dispatchEvent(
                                    new CustomEvent("created", { detail: s, bubbles: true }),
                                );
                        }}
                    >
                        New stage
                    </button></span
                >`,
        );

        if (!stage?.pk) return;

        if (order === prev || (next !== undefined && order === next)) {
            // No integer gap left between neighbours: renumber everything first.
            await Promise.all(
                bindings.map((b, i) =>
                    flowsApi.flowsBindingsPartialUpdate({
                        fsbUuid: b.pk,
                        patchedFlowStageBindingRequest: { order: (i + 1) * 10 },
                    }),
                ),
            );

            return this.reload().then(() => this.insert(after));
        }

        await attempt("Step added", () =>
            flowsApi.flowsBindingsCreate({
                flowStageBindingRequest: { target: flow.pk, stage: stage.pk, order },
            }),
        );

        this.reload();
    }

    private async removeStep(b: FlowStageBinding) {
        if (
            !(await confirmDialog(
                `Remove ${b.stageObj.name} from this flow?`,
                "The stage itself is kept and can be reused.",
                "Remove",
            ))
        )
            return;

        await attempt("Step removed", () => flowsApi.flowsBindingsDestroy({ fsbUuid: b.pk }));
        this.reload();
    }

    private toggleGates(pk: string) {
        const s = new Set(this.openGates);

        if (s.has(pk)) s.delete(pk);
        else s.add(pk);

        this.openGates = s;
    }

    protected view({ flow, bindings }: { flow: Flow; bindings: FlowStageBinding[] }) {
        const flowKind = kindFor("flows/instances")!;
        const bindingKind = kindFor("flows/bindings")!;

        const addButton = (after: number) =>
            html`<button
                class="ghost"
                style="font-size:12.5px;color:var(--ink-3)"
                @click=${() => this.insert(after)}
            >
                + insert step
            </button>`;

        return html`<div class="page-head">
                <div>
                    <a class="eyebrow" href=${href("flows")}
                        >Flows / ${purpose[flow.designation] ?? flow.designation}</a
                    >
                    <h1>${flow.name}</h1>
                    <p>Shown to people as “${flow.title}”</p>
                </div>
                <div class="row">
                    <a
                        class="btn"
                        href=${`${base}if/flow/${flow.slug}/`}
                        target="_blank"
                        rel="noopener"
                        >Run ↗</a
                    >
                    <a class="btn" href=${flow.exportUrl}>Export</a>
                    <button
                        class="danger"
                        @click=${async () => (await confirmDelete(flowKind, flow)) && navigate(href("flows"))}
                    >
                        Delete
                    </button>
                </div>
            </div>
            <div class="cols">
                <section>
                    <div class="pipeline">
                        <div class="step">
                            <div class="rail-line">
                                <span class="num" style="background:var(--good)">▶</span
                                ><span class="line"></span>
                            </div>
                            <div class="card">
                                <div class="eyebrow">Before anything runs</div>
                                <ak-next-gates
                                    target=${flow.pk}
                                    mode=${flow.policyEngineMode ?? "any"}
                                ></ak-next-gates>
                            </div>
                        </div>
                        ${bindings.length ? nothing : html`<div class="step"><span></span>${empty("This flow has no steps.", addButton(-1))}</div>`}
                        ${bindings.map(
                            (b, i) =>
                                html`<div class="step">
                                        <div class="rail-line">
                                            <span class="num">${i + 1}</span
                                            ><span class="line"></span>
                                        </div>
                                        <div class="card">
                                            <header>
                                                <a
                                                    href=${objectHref("stages/all", b.stage, b.stageObj.metaModelName)}
                                                >
                                                    <b>${b.stageObj.name}</b>
                                                    <span class="chip"
                                                        >${b.stageObj.verboseName}</span
                                                    >
                                                </a>
                                                <span class="row" style="gap:2px">
                                                    <button
                                                        class="ghost"
                                                        aria-label="Move up"
                                                        ?disabled=${i === 0}
                                                        @click=${() => this.move(i, -1)}
                                                    >
                                                        ↑
                                                    </button>
                                                    <button
                                                        class="ghost"
                                                        aria-label="Move down"
                                                        ?disabled=${i === bindings.length - 1}
                                                        @click=${() => this.move(i, 1)}
                                                    >
                                                        ↓
                                                    </button>
                                                    <button
                                                        class="ghost danger"
                                                        aria-label="Remove step"
                                                        @click=${() => this.removeStep(b)}
                                                    >
                                                        ×
                                                    </button>
                                                </span>
                                            </header>
                                            <div class="row" style="gap:4px">
                                                ${b.evaluateOnPlan ? html`<span class="chip">Checked when planned</span>` : nothing}
                                                ${b.reEvaluatePolicies ? html`<span class="chip">Re-checked when reached</span>` : nothing}
                                                ${
                                                    b.invalidResponseAction !== "retry"
                                                        ? html`<span class="chip warn"
                                                              >On invalid input:
                                                              ${humanize(b.invalidResponseAction ?? "")}</span
                                                          >`
                                                        : nothing
                                                }
                                                <button
                                                    class="chip"
                                                    aria-pressed=${this.openGates.has(b.pk)}
                                                    @click=${() => this.toggleGates(b.pk)}
                                                >
                                                    Gates & options
                                                </button>
                                            </div>
                                            ${
                                                this.openGates.has(b.pk)
                                                    ? html`<div
                                                          class="stack"
                                                          style="margin-top:12px"
                                                      >
                                                          <ak-next-gates
                                                              target=${b.policybindingmodelPtrId}
                                                              mode=${b.policyEngineMode ?? "any"}
                                                          ></ak-next-gates>
                                                          <ak-next-properties
                                                              .kind=${bindingKind}
                                                              .object=${b}
                                                              .only=${["evaluate_on_plan", "re_evaluate_policies", "invalid_response_action", "policy_engine_mode", "order"]}
                                                              @updated=${() => this.reload()}
                                                          ></ak-next-properties>
                                                      </div>`
                                                    : nothing
                                            }
                                        </div>
                                    </div>
                                    <div class="step">
                                        <span></span>
                                        <div style="margin:-10px 0 4px">${addButton(i)}</div>
                                    </div>`,
                        )}
                        <div class="step">
                            <div class="rail-line">
                                <span class="num" style="background:var(--good)">✓</span>
                            </div>
                            <div class="muted" style="padding-top:4px">
                                Done — ${humanize(flow.designation)} complete.
                            </div>
                        </div>
                    </div>
                </section>
                <div class="stack">
                    <section class="card">
                        <h2>Settings</h2>
                        <ak-next-properties
                            .kind=${flowKind}
                            .object=${flow}
                            .skip=${["stages", "policies", "cache_count", "export_url", "background_url", "background_themed_urls", "policybindingmodel_ptr_id"]}
                            @updated=${(e: CustomEvent<Flow>) => e.detail.slug !== flow.slug && navigate(href(`flows/${e.detail.slug}`))}
                        ></ak-next-properties>
                    </section>
                    <section class="card">
                        <h2>Used by</h2>
                        <ak-next-connections
                            .kind=${flowKind}
                            .object=${flow}
                        ></ak-next-connections>
                    </section>
                    <section class="card">
                        <h2>Activity</h2>
                        <ak-next-activity pk=${flow.pk}></ak-next-activity>
                    </section>
                </div>
            </div>`;
    }
}
