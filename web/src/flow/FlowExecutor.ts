import "#flow/components/ak-flow-card";
import "#flow/tabs/broadcast";
import { FlowIframeMessageController } from "./controllers/FlowIframeMessageController";
import { FlowMultitabController } from "./controllers/FlowMultitabController";

import { aki } from "#common/api/client";
import {
    APIError,
    isCausedByTimeoutError,
    parseAPIResponseError,
    pluckErrorDetail,
} from "#common/errors/network";
import { FlowMeta, globalAK } from "#common/global";

import { AKElement } from "#elements/Base";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { WithBrandConfig } from "#elements/mixins/branding";
import { LitPropertyRecord, SlottedTemplateResult } from "#elements/types";
import { exportParts } from "#elements/utils/attributes";

import {
    AKFlowAdvanceEvent,
    AKFlowInfoUpdateEvent,
    AKFlowLoadingEvent,
    AKFlowSubmitRequest,
    AKFlowUpdateChallengeRequest,
} from "#flow/events";
import { StageMapping } from "#flow/FlowExecutorStageFactory";
import { BaseStage } from "#flow/stages/base";
import type { FlowChallengeResponseRequestBody, StageHost, SubmitOptions } from "#flow/types";
import { submitAutosubmitChallenge } from "#flow/utils/autosubmit";

import { ConsoleLogger } from "#logger/browser";

import {
    ChallengeTypes,
    FlowChallengeResponseRequest,
    FlowErrorChallenge,
    FlowLayoutEnum,
    FlowsApi,
} from "@goauthentik/api";

import { spread } from "@open-wc/lit-helpers";
import { match } from "ts-pattern";

import { msg } from "@lit/localize";
import { html, PropertyValues, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";
import { unsafeHTML } from "lit/directives/unsafe-html.js";
import { until } from "lit/directives/until.js";
import { html as staticHTML, unsafeStatic } from "lit/static-html.js";

/// <reference types="../../types/lit.d.ts" />

const { flow } = globalAK();

export const DefaultFlowMeta: FlowMeta = {
    ...flow,
    layout: flow?.layout || FlowLayoutEnum.Stacked,
    title: flow?.title ?? "",
};

/**
 * An executor for authentik flows.
 *
 * Fetches and submits challenges, and renders the stage for the current one
 * into its own light DOM. Page layout belongs to `ak-flow`, which hosts
 * this element and listens for its events.
 *
 * @fires {AKFlowInfoUpdateEvent} ak-flow-info-update-event - When the challenge's flow info
 *   changes.
 * @fires {AKFlowLoadingEvent} ak-flow-loading-event - When a request to the server starts.
 * @fires {AKFlowAdvanceEvent} ak-flow-advance - On window, when the flow moves to another stage.
 * @property {ChallengeTypes | null} challenge - The current challenge to render.
 * @attr {string} slug - The slug of the flow to execute.
 */
@customElement("ak-flow-executor")
export class FlowExecutor extends WithBrandConfig(AKElement) implements StageHost {
    /**
     * Milliseconds before an in-flight challenge submission is aborted.
     * Longer than the server's write timeout, which bounds blocking stages like Duo push.
     */
    public static readonly SubmitTimeout = 90_000;

    protected override createRenderRoot() {
        return this;
    }

    //#region Properties

    @property({ type: String, attribute: "slug", useDefault: true })
    public flowSlug: string = window.location.pathname.split("/")[3];

    @property({ attribute: false })
    public challenge: ChallengeTypes | null = null;

    //#endregion

    //#region Internal State

    #logger = ConsoleLogger.prefix("flow-executor");

    #api: FlowsApi;

    /**
     * The challenge submission in flight, if any. Repeat submits share it.
     */
    #submission: Promise<boolean> | null = null;

    // Listen for challenge-forwarding events from iframe-based third-party verifiers (Device Compliance)
    #flowIframeMessageController = new FlowIframeMessageController(this);

    // Listen for authentik state-change events from other tabs
    #flowMultitabController = new FlowMultitabController(this);

    //#endregion

    //#region Accessors

    public get flowInfo() {
        return this.challenge?.flowInfo ?? null;
    }

    //region Live event handlers

    handleChallengeRequest = (event: AKFlowUpdateChallengeRequest) => {
        this.challenge = event.challenge;
    };

    handleSubordinateSubmit = (event: AKFlowSubmitRequest) => {
        // prettier-ignore
        const { request: { payload, options } } = event;
        this.submit(payload, options);
    };

    //endregion

    //#region Lifecycle

    constructor() {
        super();
        this.#api = aki(FlowsApi);
        this.addController(this.#flowIframeMessageController);
        this.addController(this.#flowMultitabController);
        this.addEventListener(AKFlowUpdateChallengeRequest.eventName, this.handleChallengeRequest);
        this.addEventListener(AKFlowSubmitRequest.eventName, this.handleSubordinateSubmit);
    }

    //#region Listeners

    private setFlowErrorChallenge(error: APIError | string) {
        this.challenge = {
            component: "ak-stage-flow-error",
            error: pluckErrorDetail(error),
            requestId: "",
        } satisfies FlowErrorChallenge as ChallengeTypes;
    }

    public refresh = async (): Promise<boolean> => {
        if (!this.flowSlug) {
            this.#logger.debug("Skipping refresh, no flow slug provided");

            return false;
        }

        const request = this.#api.flowsExecutorGet({
            flowSlug: this.flowSlug,
            query: window.location.search.substring(1),
        });

        this.dispatchEvent(new AKFlowLoadingEvent(request));

        return request
            .then((challenge) => {
                this.challenge = challenge;

                return !!this.challenge;
            })
            .catch(async (error) => {
                const parsedError = await parseAPIResponseError(error);
                showAPIErrorMessage(parsedError);
                this.setFlowErrorChallenge(parsedError);

                return false;
            });
    };

    protected override async firstUpdated(changed: PropertyValues<this>): Promise<void> {
        super.firstUpdated(changed);

        this.refresh().then(() => {
            window.dispatchEvent(new AKFlowAdvanceEvent());
        });
    }

    protected override updated(changedProperties: PropertyValues<this>) {
        super.updated(changedProperties);

        if (changedProperties.has("challenge") && this.challenge?.flowInfo) {
            this.dispatchEvent(new AKFlowInfoUpdateEvent(this.challenge.flowInfo));
        }
    }

    //#endregion

    //#region Public Methods

    public submit = async (
        payload?: FlowChallengeResponseRequestBody,
        options?: SubmitOptions,
    ): Promise<boolean> => {
        if (this.#submission) {
            this.#logger.debug("Skipping submit, a submission is already in flight");

            return this.#submission;
        }

        if (!payload) throw new Error("No payload provided");

        if (!this.challenge) throw new Error("No challenge provided");

        if (!this.flowSlug) {
            if (import.meta.env.AK_BUNDLER === "storybook") {
                this.#logger.debug("Skipping submit flow slug check in storybook");

                return true;
            }

            throw new Error("No flow slug provided");
        }

        // This order is deliberate; the executor always specifies the component token.
        const flowChallengeResponseRequest = {
            ...payload,
            component: this.challenge.component as FlowChallengeResponseRequest["component"],
        } as FlowChallengeResponseRequest;

        const submission = this.#api
            .flowsExecutorSolve(
                {
                    flowSlug: this.flowSlug,
                    query: window.location.search.substring(1),
                    flowChallengeResponseRequest,
                },
                { signal: AbortSignal.timeout(FlowExecutor.SubmitTimeout) },
            )
            .then((challenge) => {
                window.dispatchEvent(new AKFlowAdvanceEvent());

                if (challenge.component === "ak-stage-autosubmit") {
                    submitAutosubmitChallenge(challenge);
                    this.inert = true;

                    return true;
                }

                this.challenge = challenge;

                return !this.challenge.responseErrors;
            })
            .catch((error: APIError) => {
                if (isCausedByTimeoutError(error)) {
                    this.setFlowErrorChallenge(
                        msg("The request timed out. Please try again.", {
                            id: "flow.executor.submit.timeout.error",
                        }),
                    );

                    return false;
                }

                this.setFlowErrorChallenge(error);

                return false;
            })
            .finally(() => {
                this.#submission = null;
            });

        this.#submission = submission;

        if (!options?.invisible) {
            // The settled submission, not the raw request: it never rejects, and it
            // resolves only after the next challenge is set.
            this.dispatchEvent(new AKFlowLoadingEvent(submission));
        }

        return submission;
    };

    //#region Render Challenge

    protected async renderChallenge(challenge: ChallengeTypes): Promise<TemplateResult> {
        const stageEntry = StageMapping.registry.get(challenge.component);

        // The special cases!
        if (!stageEntry) {
            if (challenge.component === "xak-flow-shell") {
                return html`${unsafeHTML(challenge.body)}`;
            }

            return this.renderChallengeError(
                `No stage found for component: ${challenge.component}`,
            );
        }

        const challengeProps: LitPropertyRecord<BaseStage<NonNullable<typeof challenge>, object>> =
            {
                ".challenge": challenge,
                ".host": this,
            };

        const litParts = {
            part: "challenge",
            exportparts: exportParts(
                ["additional-actions", "footer-band", "source-icon"],
                "challenge",
            ),
        };

        let mapping: StageMapping;

        try {
            mapping = await StageMapping.from(stageEntry);
        } catch (error: unknown) {
            return this.renderChallengeError(error);
        }

        const { tag, variant } = mapping;

        const props = spread(
            match(variant)
                .with("challenge", () => challengeProps)
                .with("standard", () => ({ ...challengeProps, ...litParts }))
                .exhaustive(),
        );

        return staticHTML`<${unsafeStatic(tag)} ${props}></${unsafeStatic(tag)}>`;
    }

    protected renderChallengeError(error: unknown): TemplateResult {
        const detail = pluckErrorDetail(error);

        // eslint-disable-next-line no-console
        console.trace(error);

        const errorChallenge: FlowErrorChallenge = {
            component: "ak-stage-flow-error",
            error: detail,
            requestId: "",
        };

        return html`<ak-stage-flow-error .challenge=${errorChallenge}></ak-stage-flow-error>`;
    }

    //#endregion

    //#region Render

    protected renderLoading(): SlottedTemplateResult {
        return html`<ak-flow-card loading>
            <span slot="title">${DefaultFlowMeta.title}</span>
        </ak-flow-card>`;
    }

    protected override render(): SlottedTemplateResult {
        const { challenge } = this;

        return guard([challenge], () => {
            return challenge?.component
                ? until(this.renderChallenge(challenge))
                : this.renderLoading();
        });
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-flow-executor": FlowExecutor;
    }
}
