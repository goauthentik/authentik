import "#elements/locale/ak-locale-select";
import "#flow/components/ak-brand-links";
import "#flow/FlowExecutor";
import "#flow/inspector/FlowInspectorButton";
import Styles from "./FlowExecutor.css" with { type: "bundled-text" };
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFDrawer from "@patternfly/patternfly/components/Drawer/drawer.css";
import PFEmptyState from "@patternfly/patternfly/components/EmptyState/empty-state.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFLogin from "@patternfly/patternfly/components/Login/login.css";
import PFSpinner from "@patternfly/patternfly/components/Spinner/spinner.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";

import { applyBackgroundImageProperty, resolveThemedUrl } from "#common/theme";

import { Interface } from "#elements/Interface";
import { showMessage } from "#elements/messages/MessageContainer";
import { WithBrandConfig } from "#elements/mixins/branding";
import { SlottedTemplateResult } from "#elements/types";
import { ThemedImage } from "#elements/utils/images";
import { createSlot } from "#elements/utils/slots";

import { AKFlowInfoUpdateEvent, AKFlowLoadingEvent } from "#flow/events";
import { DefaultFlowMeta } from "#flow/FlowExecutor";
import { flowMessages } from "#flow/messages";

import { ContextualFlowInfo, FlowLayoutEnum } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { CSSResult, html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";

/**
 * The application shell for authentik flows.
 *
 * Owns the page layout, branding, background, and loading overlays. Hosts a slotted
 * `ak-flow-executor` in the document tree so its stages stay reachable by password
 * managers and automation.
 *
 * @attr {string} slug - The slug of the flow to execute.
 * @attr {FlowLayoutEnum} data-layout - The page layout variant.
 * @slot flow-executor - The flow executor element.
 * @slot footer - The page-level footer content.
 * @slot placeholder - Content shown before the executor is defined.
 * @slot overlay-card - Loading overlay placed over the card.
 * @slot overlay-viewport - Loading overlay placed over the viewport, used on small screens and sidebar layouts.
 * @part main - The main container for the flow content.
 * @part content - The container for the frame background.
 * @part content-iframe - The iframe element when using a frame background layout.
 * @part footer - The footer container.
 * @part locale-select - The locale select component.
 * @part branding - The branding element.
 * @part locale-select-label - The label of the locale select component.
 * @part locale-select-select - The select element of the locale select component.
 */
@customElement("ak-flow")
export class Flow extends WithBrandConfig(Interface) {
    public static readonly DefaultLayout: FlowLayoutEnum = DefaultFlowMeta.layout;

    public static styles: CSSResult[] = [
        PFEmptyState,
        PFLogin,
        PFDrawer,
        PFButton,
        PFTitle,
        PFList,
        PFSpinner,
        Styles,
    ];

    //#region Properties

    @property({ type: String })
    public slug: string = window.location.pathname.split("/")[3];

    @property({ type: String, attribute: "data-layout", useDefault: true, reflect: true })
    public layout: FlowLayoutEnum = Flow.DefaultLayout;

    @state()
    public flowInfo: ContextualFlowInfo | null = null;

    @state()
    protected loading = false;

    //#endregion

    //#region Slots

    #executorSlot = createSlot("flow-executor", this.ownerDocument);
    #overlayCardSlot = createSlot("overlay-card", this.ownerDocument);
    #overlayViewportSlot = createSlot("overlay-viewport", this.ownerDocument);
    #footerSlot = createSlot("footer", this.ownerDocument);

    //#endregion

    //#region Lifecycle

    constructor() {
        super();
        this.addEventListener(AKFlowInfoUpdateEvent.eventName, this.#flowInfoListener);
        this.addEventListener(AKFlowLoadingEvent.eventName, this.#loadingListener);
    }

    #flowInfoListener = (event: AKFlowInfoUpdateEvent) => {
        const { flowInfo } = event;

        if (!flowInfo) return;

        this.flowInfo = flowInfo;
        this.layout = flowInfo.layout || Flow.DefaultLayout;

        for (const message of flowMessages(flowInfo.messages)) {
            showMessage(message);
        }
    };

    #loadingListener = (event: AKFlowLoadingEvent) => {
        this.loading = true;

        event.awaiter.finally(() => {
            this.loading = false;
        });
    };

    get #layoutUsesSidebarFrames() {
        return (
            this.layout === FlowLayoutEnum.SidebarLeftFrameBackground ||
            this.layout === FlowLayoutEnum.SidebarRightFrameBackground
        );
    }

    #synchronizeBackground() {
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
    }

    protected override updated(changedProperties: PropertyValues<this>) {
        super.updated(changedProperties);

        if (changedProperties.has("flowInfo")) {
            this.setTitle(this.flowInfo?.title);
        }

        if (changedProperties.has("flowInfo") || changedProperties.has("activeTheme")) {
            this.#synchronizeBackground();
        }
    }

    //#endregion

    //#region Render

    protected renderFrameBackground(): SlottedTemplateResult {
        return guard([this.layout, this.flowInfo], () => {
            if (!this.#layoutUsesSidebarFrames) return null;

            const src = this.flowInfo?.background;

            if (!src) return null;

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
        const overlaysVisible = this.loading && this.flowInfo;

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
                ${overlaysVisible ? this.#overlayCardSlot : null} ${this.#executorSlot}
            </main>
            ${overlaysVisible ? this.#overlayViewportSlot : null} ${this.renderFooter()}
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-flow": Flow;
    }
}
