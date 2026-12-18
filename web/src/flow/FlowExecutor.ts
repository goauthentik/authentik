import "#elements/LoadingOverlay";
import "#elements/locale/ak-locale-select";
import "#flow/components/ak-brand-footer";
import "#flow/components/ak-flow-card";
import "#flow/inspector/FlowInspectorButton";
import "#flow/tabs/broadcast";
import { FlowIframeMessageController } from "./controllers/FlowIframeMessageController";
import { FlowMultitabController } from "./controllers/FlowMultitabController";
import Styles from "./FlowExecutor.css" with { type: "bundled-text" };
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFDrawer from "@patternfly/patternfly/components/Drawer/drawer.css";
import PFEmptyState from "@patternfly/patternfly/components/EmptyState/empty-state.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFLogin from "@patternfly/patternfly/components/Login/login.css";
import PFSpinner from "@patternfly/patternfly/components/Spinner/spinner.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";

import { aki } from "#common/api/client";
import {
    APIError,
    isCausedByTimeoutError,
    parseAPIResponseError,
    pluckErrorDetail,
} from "#common/errors/network";
import { FlowMeta, globalAK } from "#common/global";
import { applyBackgroundImageProperty, resolveThemedUrl } from "#common/theme";

import { Interface } from "#elements/Interface";
import { showAPIErrorMessage, showMessage } from "#elements/messages/MessageContainer";
import { WithBrandConfig } from "#elements/mixins/branding";
import { LitPropertyRecord, SlottedTemplateResult } from "#elements/types";
import { exportParts } from "#elements/utils/attributes";
import { ThemedImage } from "#elements/utils/images";
import { createSlot } from "#elements/utils/slots";

import {
    AKFlowAdvanceEvent,
    AKFlowSubmitRequest,
    AKFlowUpdateChallengeRequest,
} from "#flow/events";
import { StageMapping } from "#flow/FlowExecutorStageFactory";
import { flowMessages } from "#flow/messages";
import { BaseStage } from "#flow/stages/base";
import { CAPTCHA_SLOT } from "#flow/stages/captcha/shared";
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
import { CSSResult, html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";
import { unsafeHTML } from "lit/directives/unsafe-html.js";
import { until } from "lit/directives/until.js";
import { html as staticHTML, unsafeStatic } from "lit/static-html.js";

/// <reference types="../../types/lit.d.ts" />

const { flow } = globalAK();

const DefaultFlowMeta: FlowMeta = {
    ...flow,
    layout: flow?.layout || FlowLayoutEnum.Stacked,
    title: flow?.title ?? "",
};

/**
 * What the executor is doing with its current challenge.
 */
export type FlowExecutorState =
    | { kind: "loading"; challenge: ChallengeTypes | null }
    | { kind: "ready"; challenge: ChallengeTypes | null }
    | {
          kind: "submitting";
          challenge: ChallengeTypes | null;
          submission: Promise<boolean>;
          invisible: boolean;
      };

/**
 * An executor for authentik flows.
 *
 * @property {ChallengeTypes | null} challenge - The current challenge to render.
 * @attr {string} slug - The slug of the flow to execute.
 * @part main - The main container for the flow content.
 * @part content - The container for the stage content.
 * @part content-iframe - The iframe element when using a frame background layout.
 * @part footer - The footer container.
 * @part locale-select - The locale select component.
 * @part branding - The branding element, used for the background image in some layouts.
 * @slot overlay-card - Loading overlay placed over the card.
 * @slot overlay-viewport - Loading overlay placed over the viewport, used on small screens and sidebar layouts.
 * @part challenge-additional-actions - Container in stages which have additional actions.
 * @part challenge-footer-band - Container for the stage footer, used for additional actions in some stages.
 * @part challenge-source-icon - The icon of a source on the identification stage.
 * @part locale-select-label - The label of the locale select component.
 * @part locale-select-select - The select element of the locale select component.
 */
@customElement("ak-flow-executor")
export class FlowExecutor extends WithBrandConfig(Interface) implements StageHost {
    public static readonly DefaultLayout: FlowLayoutEnum = DefaultFlowMeta.layout;

    /**
     * Milliseconds before an in-flight challenge submission is aborted.
     * Longer than the server's write timeout, which bounds blocking stages like Duo push.
     */
    public static readonly SubmitTimeout = 90_000;

    //#region Styles

    static styles: CSSResult[] = [
        PFEmptyState,
        PFLogin,
        PFDrawer,
        PFButton,
        PFTitle,
        PFList,
        PFSpinner,
        Styles,
    ];

    //#endregion

    //#region Properties

    @property({ type: String, attribute: "slug", useDefault: true })
    public flowSlug: string = window.location.pathname.split("/")[3];

    @state()
    protected executorState: FlowExecutorState = { kind: "loading", challenge: null };

    @property({ attribute: false })
    public get challenge(): ChallengeTypes | null {
        return this.executorState.challenge;
    }

    public set challenge(challenge: ChallengeTypes | null) {
        const previous = this.executorState.challenge;

        this.executorState = { ...this.executorState, challenge };
        this.requestUpdate("challenge", previous);
    }

    public get loading(): boolean {
        const { executorState } = this;

        return (
            executorState.kind === "loading" ||
            (executorState.kind === "submitting" && !executorState.invisible)
        );
    }

    public set loading(loading: boolean) {
        // A submission settles its own state.
        if (this.executorState.kind === "submitting") return;

        this.executorState = {
            kind: loading ? "loading" : "ready",
            challenge: this.executorState.challenge,
        };
    }

    @property({ type: String, attribute: "data-layout", useDefault: true, reflect: true })
    public layout: FlowLayoutEnum = FlowExecutor.DefaultLayout;

    //#endregion

    //#region Internal State

    #logger = ConsoleLogger.prefix("flow-executor");

    #api: FlowsApi;

    // Listen for challenge-forwarding events from iframe-based third-party verifiers (Device Compliance)
    #flowIframeMessageController = new FlowIframeMessageController(this);

    // Listen for authentik state-change events from other tabs
    #flowMultitabController = new FlowMultitabController(this);

    //#endregion

    // #region Slots

    #overlayCardSlot = createSlot("overlay-card", this.ownerDocument);
    #overlayViewportSlot = createSlot("overlay-viewport", this.ownerDocument);
    #footerSlot = createSlot("footer", this.ownerDocument);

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

    /**
     * Synchronize flow info such as background image with the current state.
     */
    get #layoutUsesSidebarFrames() {
        return (
            this.layout === FlowLayoutEnum.SidebarLeftFrameBackground ||
            this.layout === FlowLayoutEnum.SidebarRightFrameBackground
        );
    }

    #synchronizeFlowInfo() {
        if (!this.flowInfo || this.#layoutUsesSidebarFrames) return;

        const background = resolveThemedUrl(
            this.activeTheme,
            this.flowInfo.backgroundThemedUrls,
            this.flowInfo.background,
        );

        // Storybook has a different document structure, so we need to adjust the target accordingly.
        const target =
            import.meta.env.AK_BUNDLER === "storybook"
                ? this.closest<HTMLDivElement>(".docs-story")
                : this.ownerDocument.body;

        applyBackgroundImageProperty(background, { target });

        for (const message of flowMessages(this.challenge?.flowInfo?.messages)) {
            showMessage(message);
        }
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

        this.loading = true;

        return this.#api
            .flowsExecutorGet({
                flowSlug: this.flowSlug,
                query: window.location.search.substring(1),
            })
            .then((challenge) => {
                this.challenge = challenge;

                return !!this.challenge;
            })
            .catch(async (error) => {
                const parsedError = await parseAPIResponseError(error);
                showAPIErrorMessage(parsedError);
                this.setFlowErrorChallenge(parsedError);

                return false;
            })
            .finally(() => {
                this.loading = false;
            });
    };

    protected override async firstUpdated(changed: PropertyValues<this>): Promise<void> {
        super.firstUpdated(changed);

        this.refresh().then(() => {
            window.dispatchEvent(new AKFlowAdvanceEvent());
        });
    }

    protected synchronizeTitle(): void {
        this.setTitle(this.challenge?.flowInfo?.title);
    }

    // DOM post-processing has to happen after the render.
    protected override updated(changedProperties: PropertyValues<this>) {
        super.updated(changedProperties);

        this.synchronizeTitle();

        if (changedProperties.has("challenge") && this.challenge?.flowInfo) {
            this.layout = this.challenge?.flowInfo?.layout || FlowExecutor.DefaultLayout;
        }

        if (changedProperties.has("flowInfo") || changedProperties.has("activeTheme")) {
            this.#synchronizeFlowInfo();
        }
    }

    //#endregion

    //#region Public Methods

    public submit = async (
        payload?: FlowChallengeResponseRequestBody,
        options?: SubmitOptions,
    ): Promise<boolean> => {
        if (this.executorState.kind === "submitting") {
            this.#logger.debug("Skipping submit, a submission is already in flight");

            return this.executorState.submission;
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
                this.executorState = { kind: "ready", challenge: this.executorState.challenge };
            });

        this.executorState = {
            kind: "submitting",
            challenge: this.executorState.challenge,
            submission,
            invisible: !!options?.invisible,
        };

        return submission;
    };

    //#region Render Challenge

    protected async renderChallenge(challenge: ChallengeTypes) {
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

        // Forwarded so a stage can project light-DOM content of ours into its own shadow
        // root. A stage whose shadow root has no matching slot simply renders nothing here.
        return staticHTML`<${unsafeStatic(tag)} ${props}>
            <slot name="${unsafeStatic(CAPTCHA_SLOT)}" slot="${unsafeStatic(CAPTCHA_SLOT)}"></slot>
        </${unsafeStatic(tag)}>`;
    }

    protected renderChallengeError(error: unknown): SlottedTemplateResult {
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

    protected renderFrameBackground(): SlottedTemplateResult {
        return guard([this.layout, this.challenge], () => {
            if (!this.#layoutUsesSidebarFrames) return;

            const src = this.challenge?.flowInfo?.background;

            if (!src) return null;

            // An admin sets the background: an uploaded file, which authentik serves with a sandbox
            // CSP, or an external page.
            /* oxlint-disable goauthentik/iframe-sandbox */
            return html`
                <div class="ak-c-login__content" part="content">
                    <iframe
                        class="ak-c-login__content-iframe"
                        part="content-iframe"
                        name="flow-content-frame"
                        src=${src}
                    ></iframe>
                </div>
            `;
            /* oxlint-enable goauthentik/iframe-sandbox */
        });
    }

    protected renderFooter(): SlottedTemplateResult {
        return guard([this.layout], () => {
            return html`<footer
                aria-label=${msg("Site footer")}
                name="site-footer"
                part="footer"
                class="pf-c-login__footer ${
                    this.layout === FlowLayoutEnum.Stacked ? "pf-m-dark" : ""
                }"
            >
                ${this.#footerSlot}
            </footer>`;
        });
    }

    protected override render(): SlottedTemplateResult {
        const { challenge, loading } = this;
        const overlaysVisible = loading && challenge;

        return html`<div class="pf-c-login" data-layout=${this.layout} part="login">
            <ak-locale-select
                part="locale-select"
                exportparts="label:locale-select-label,select:locale-select-select"
                class="pf-m-dark"
            ></ak-locale-select>
            ${this.renderFrameBackground()}
            <header class="pf-c-login__header">
                <ak-flow-inspector-button></ak-flow-inspector-button>
            </header>
            <main
                data-layout=${this.layout}
                class="pf-c-login__main"
                aria-label=${msg("Authentication form")}
                part="main"
            >
                <div class="pf-c-login__main-header pf-c-brand" part="branding">
                    ${ThemedImage({
                        src: this.brandingLogo,
                        alt: msg("authentik Logo"),
                        className: "branding-logo",
                        theme: this.activeTheme,
                        themedUrls: this.brandingLogoThemedUrls,
                    })}
                </div>
                ${overlaysVisible ? this.#overlayCardSlot : null}
                ${guard([challenge], () => {
                    return challenge?.component
                        ? until(this.renderChallenge(challenge))
                        : this.renderLoading();
                })}
            </main>
            ${overlaysVisible ? this.#overlayViewportSlot : null} ${this.renderFooter()}
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-flow-executor": FlowExecutor;
    }
}
