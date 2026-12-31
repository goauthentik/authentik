import "#elements/EmptyState";
import "#user/LibraryApplication/index";
import "#elements/ak-tooltip";
import "./ak-library-application-empty-list.js";
import Styles from "./ak-library-impl.css";
import AKLibraryApplicationListStyles from "./ApplicationList.css";
import { AKLibraryApplicationList } from "./ApplicationList.js";
import { appHasLaunchUrl } from "./LibraryPageImpl.utils.js";
import { ViewMode } from "./types.js";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFDivider from "@patternfly/patternfly/components/Divider/divider.css";
import PFDropdown from "@patternfly/patternfly/components/Dropdown/dropdown.css";
import PFEmptyState from "@patternfly/patternfly/components/EmptyState/empty-state.css";
import PFFormControl from "@patternfly/patternfly/components/FormControl/form-control.css";
import PFPage from "@patternfly/patternfly/components/Page/page.css";
import PFGrid from "@patternfly/patternfly/layouts/Grid/grid.css";
import PFDisplay from "@patternfly/patternfly/utilities/Display/display.css";
import PFSpacing from "@patternfly/patternfly/utilities/Spacing/spacing.css";

import { StorageAccessor } from "#common/storage/accessor";
import type { PersistenceKey } from "#common/storage/shared";
import { compareLocalized } from "#common/ui/locale/format";
import { plural } from "#common/ui/locale/plurals";
import { groupBy } from "#common/utils";

import { AKSkipToContent } from "#elements/a11y/ak-skip-to-content";
import { AKElement } from "#elements/Base";
import { intersectionObserver } from "#elements/decorators/intersection-observer";
import { canAccessAdmin, WithSession } from "#elements/mixins/session";
import { navigate } from "#elements/router/core/navigation";
import { SlottedTemplateResult } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";
import { FocusTarget } from "#elements/utils/focus";
import { isInteractiveElement } from "#elements/utils/interactivity";
import { isFirefox } from "#elements/utils/useragent";

import type { Application } from "@goauthentik/api";

import Fuse from "fuse.js";

import { msg, str } from "@lit/localize";
import { html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";
import { createRef } from "lit/directives/ref.js";

function createViewToggleContent(
    viewMode: ViewMode,
): [label: string, template: SlottedTemplateResult] {
    if (viewMode === ViewMode.Grid) {
        return [
            msg("Switch to list view", {
                id: "user.library.view-toggle.to-list",
                desc: "Tooltip on the library view toggle when grid view is active",
            }),
            html`<svg
                xmlns="http://www.w3.org/2000/svg"
                class="ak-c-vector-icon"
                fill="currentColor"
                aria-hidden="true"
                viewBox="0 0 32 32"
            >
                <path
                    d="M10 6h18v2H10zM10 24h18v2H10zM10 15h18v2H10zM4 15h2v2H4zM4 6h2v2H4zM4 24h2v2H4z"
                />
            </svg>`,
        ];
    }

    return [
        msg("Switch to grid view", {
            id: "user.library.view-toggle.to-grid",
            desc: "Tooltip on the library view toggle when list view is active",
        }),
        html`<svg
            xmlns="http://www.w3.org/2000/svg"
            class="ak-c-vector-icon"
            fill="currentColor"
            aria-hidden="true"
            viewBox="0 0 32 32"
        >
            <path
                d="M12 4H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2m0 8H6V6h6ZM26 4h-6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2m0 8h-6V6h6ZM12 18H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-6a2 2 0 0 0-2-2m0 8H6v-6h6ZM26 18h-6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-6a2 2 0 0 0-2-2m0 8h-6v-6h6Z"
            />
        </svg>`,
    ];
}

/**
 * List of Applications available
 *
 * Properties:
 * apps: a list of the applications available to the user.
 *
 * Aggregates two functions:
 *
 * - Display the list of applications available to the user
 * - Filter that list using the search bar
 */
@customElement("ak-library-impl")
export class LibraryPage extends WithSession(AKElement) {
    // TODO: Remove the migration in 2027.2 or later. See #27036
    static readonly ViewModeStorage = StorageAccessor.local("ak:library:view_mode").migrateFrom(
        "library-view-mode" as PersistenceKey,
    );

    /**
     * Maximum number of items to show in the datalist for search suggestions.
     */
    static readonly MAX_DATA_LIST_ITEMS = 5;
    /**
     * Whether to enable the datalist for search suggestions.
     *
     * @remarks
     *   Disabled on Firefox due to performance issues between renders.
     */
    static DataListEnabled = !isFirefox();

    static styles = [
        // ---

        PFDisplay,
        PFEmptyState,
        PFPage,
        PFContent,
        PFFormControl,
        PFButton,
        PFCard,
        PFDivider,
        PFDropdown,
        PFGrid,
        PFSpacing,
        AKLibraryApplicationListStyles,
        Styles,
    ];

    //#region Properties

    /**
     * Controls showing the "Switch to Admin" button.
     */
    public get admin() {
        return canAccessAdmin(this.currentUser);
    }

    #applications: Application[] = [];

    /**
     * The _complete_ list of applications for this user. Not paginated.
     *
     * @attr
     */
    @property({ attribute: false, type: Array })
    public get apps(): Application[] {
        return this.#applications;
    }

    public set apps(value: Application[]) {
        this.#applications = value;

        this.fuse.setCollection(this.searchEnabled ? this.#applications : []);
    }

    public get searchEnabled(): boolean {
        return this.uiConfig.enabledFeatures.search ?? true;
    }

    //#endregion

    //#region State

    protected autofocusTarget = new FocusTarget<HTMLInputElement>();
    public override focus = () => this.autofocusTarget.focus({ preventScroll: true });

    protected get selectedApp(): Application | null {
        if (!this.query) return null;

        return this.visibleApplications[0] || null;
    }

    @intersectionObserver()
    public visible = false;

    @state()
    protected visibleApplications: Application[] = [];

    @state()
    protected viewMode: ViewMode = LibraryPage.ViewModeStorage.read(ViewMode.Grid);

    /**
     * The active element to select when the user presses Enter outside of a form.
     */
    protected targetRef = createRef<HTMLElement>();

    #query: string | null = null;

    protected get query(): string | null {
        return this.#query;
    }

    protected set query(nextQuery: string | null) {
        this.#query = nextQuery;

        if (nextQuery && this.searchEnabled) {
            this.visibleApplications = this.fuse
                .search(nextQuery)
                .map((result) => result.item)
                .filter(appHasLaunchUrl);
        } else {
            this.visibleApplications = this.apps.filter(appHasLaunchUrl);
        }

        const url = new URL(window.location.href);

        if (this.#query) {
            url.searchParams.set("q", this.#query);
        } else {
            url.searchParams.delete("q");
        }

        navigate(url, { mode: "replace" });
    }

    protected fuse = new Fuse<Application>([], {
        keys: [
            { name: "name", weight: 3 },
            "slug",
            "group",
            { name: "metaDescription", weight: 0.5 },
            { name: "metaPublisher", weight: 0.5 },
        ],
        findAllMatches: true,
        includeScore: true,
        shouldSort: true,
        ignoreFieldNorm: true,
        threshold: 0.3,
    });

    public pageTitle = msg("Application Dashboard");

    //#region Lifecycle

    constructor() {
        super();
        this.#gridModeMatcher = matchMedia("(width > 768px)");

        this.#gridModeMatcher.addEventListener("change", this.#gridModeMediaQueryListener, {
            passive: true,
        });
    }

    public override connectedCallback() {
        super.connectedCallback();

        this.query = new URLSearchParams(window.location.search).get("q") || "";

        this.addEventListener(
            "focus",
            this.autofocusTarget.toEventListener({
                preventScroll: true,
            }),
        );

        document.addEventListener("visibilitychange", this.#visibilityListener);

        window.addEventListener("keydown", this.#rootKeyDownListener);

        this.synchronizeViewModeWithMediaQuery();
    }

    public override disconnectedCallback() {
        super.disconnectedCallback();

        document.removeEventListener("visibilitychange", this.#visibilityListener);
        window.removeEventListener("keydown", this.#rootKeyDownListener);
    }

    public override firstUpdated(changedProperties: PropertyValues<this>): void {
        super.firstUpdated(changedProperties);

        requestAnimationFrame(() => {
            this.focus();
            const { target } = this.autofocusTarget;

            if (!target) return;

            // Place cursor at end of input.
            target.selectionEnd = target.value.length;
            target.selectionStart = target.value.length;
        });
    }

    //#endregion

    //#region Event Listeners

    #inputListener = (event: KeyboardEvent) => {
        const inputElement = event.target as HTMLInputElement;

        this.query = inputElement.value;
    };

    /**
     * Open the row `targetRef` points at, once the render that binds it has run.
     *
     * `selectedApp` is null while the query is empty, so no row carries the ref
     * until a query exists. Committing a search from empty dispatches `input`
     * and `change` in the same task: the query setter has narrowed
     * `visibleApplications` synchronously, but Lit's re-render — and with it the
     * ref binding — is still pending. Reading `targetRef` before awaiting would
     * find the previous render's element, or nothing at all on a first search.
     */
    async #openSelected(): Promise<void> {
        await this.updateComplete;

        const target = this.targetRef.value;

        if (!target) return;

        target.focus();
        target.click();
    }

    #changeListener = () => {
        if (this.visibleApplications.length !== 1) return;

        this.#openSelected();
    };

    #submitListener = (event: SubmitEvent) => {
        event.preventDefault();

        this.#openSelected();
    };

    #rootKeyDownListener = (event: KeyboardEvent) => {
        if (event.defaultPrevented || event.key !== "Enter") {
            return;
        }

        if (this.autofocusTarget.target?.matches(":focus")) {
            // Let the input handle the event.
            return;
        }

        if (this.renderRoot instanceof ShadowRoot) {
            const focusedElement = this.renderRoot.activeElement;

            if (isInteractiveElement(focusedElement)) {
                focusedElement.click();
            }
        }
    };

    #visibilityListener = () => {
        if (document.visibilityState !== "visible") return;

        if (!this.visible) return;

        this.focus();
    };

    #synchronizeViewModeAnimationFrame = -1;

    #gridModeMatcher: MediaQueryList;
    #gridModeMediaQueryListener = (event: MediaQueryListEvent) => {
        cancelAnimationFrame(this.#synchronizeViewModeAnimationFrame);

        this.#synchronizeViewModeAnimationFrame = requestAnimationFrame(() => {
            this.synchronizeViewModeWithMediaQuery(event.matches);
        });
    };

    protected synchronizeViewModeWithMediaQuery(matches = this.#gridModeMatcher.matches) {
        if (!matches) {
            this.viewMode = ViewMode.List;

            return;
        }

        this.viewMode = LibraryPage.ViewModeStorage.read(ViewMode.Grid);
    }

    //#endregion

    //#region Rendering

    renderApps() {
        const { currentUser, selectedApp } = this;
        const { layout, theme, enabledFeatures } = this.uiConfig;

        const editable = currentUser?.isSuperuser && enabledFeatures.applicationEdit;

        const groupedApps = groupBy(this.visibleApplications, (app) => app.group || "").sort(
            ([groupLabelA, groupAppsA], [groupLabelB, groupAppsB]) => {
                if (selectedApp) {
                    if (groupAppsA.includes(selectedApp)) return -1;

                    if (groupAppsB.includes(selectedApp)) return 1;
                }

                return compareLocalized(groupLabelA, groupLabelB);
            },
        );

        return AKLibraryApplicationList({
            editable,
            layout: layout.type,
            viewMode: this.viewMode,
            background: theme.cardBackground,
            selectedApp,
            groupedApps,
            targetRef: this.targetRef,
        });
    }

    #viewToggleListener = () => {
        const next = this.viewMode === ViewMode.Grid ? ViewMode.List : ViewMode.Grid;
        this.viewMode = next;

        LibraryPage.ViewModeStorage.write(next);
    };

    protected renderViewToggle(): SlottedTemplateResult {
        const { viewMode } = this;

        return guard([viewMode], () => {
            const [tooltipContent, icon] = createViewToggleContent(viewMode);

            return html`<ak-tooltip class="library-view-toggle-tooltip" placement="top">
                <button
                    id="library-view-toggle-button"
                    class="pf-c-button pf-m-plain library-view-toggle"
                    part="view-toggle"
                    type="button"
                    aria-labelledby="library-view-toggle-label"
                    aria-pressed=${viewMode === ViewMode.List}
                    @click=${this.#viewToggleListener}
                >
                    ${icon}
                </button>
                <span slot="tooltip" id="library-view-toggle-label">${tooltipContent}</span>
            </ak-tooltip>`;
        });
    }

    protected renderSearch() {
        const showDataList = LibraryPage.DataListEnabled && this.viewMode === ViewMode.Grid;

        return html`<search title=${msg("Applications")}>
            <form @submit=${this.#submitListener} id="application-search-form">
                <input
                    ${this.autofocusTarget.toRef()}
                    part="search-input"
                    name="application-search"
                    id="application-search-input"
                    @input=${this.#inputListener}
                    @change=${this.#changeListener}
                    type="search"
                    autocomplete="off"
                    spellcheck="false"
                    class="pf-c-form-control"
                    autofocus
                    placeholder=${msg("Search for an application by name...")}
                    value=${ifPresent(this.query)}
                    list=${ifPresent(showDataList, "application-search-options")}
                    aria-describedby="search-action-hint"
                />
                ${this.renderDataList(showDataList)}

                <span id="search-action-hint" class="sr-only">
                    ${
                        this.selectedApp
                            ? msg(str`Press Enter to open ${this.selectedApp.name}`, {
                                  id: "user.library.search.enter-to-open-hint",
                                  desc: "Screen reader hint to inform the user they can open the selected application by pressing Enter",
                              })
                            : msg("Type to filter applications", {
                                  id: "user.library.search.type-to-filter-hint",
                                  desc: "Screen reader hint to inform the user they can filter the application list by typing",
                              })
                    }
                </span>
            </form>
        </search>`;
    }

    protected renderDataList(showDataList = LibraryPage.DataListEnabled) {
        if (!showDataList) {
            return nothing;
        }

        return html`<datalist id="application-search-options">
            ${this.visibleApplications.slice(0, LibraryPage.MAX_DATA_LIST_ITEMS).map((app) => {
                return html`<option value=${app.name}></option>`;
            })}
        </datalist>`;
    }

    protected renderNoAppsFound() {
        return html`<div class="pf-c-empty-state pf-m-full-height" tabindex="-1">
            <div class="pf-c-empty-state__content">
                <i class="fas fa-cubes pf-c-empty-state__icon" aria-hidden="true"></i>
                <h3 class="pf-c-title pf-m-lg" id="no-results-title">
                    ${msg("Search returned no results.")}
                </h3>
            </div>
        </div>`;
    }

    protected renderState() {
        if (!this.apps.some(appHasLaunchUrl)) {
            return html`<ak-library-application-empty-list
                ?admin=${this.admin}
            ></ak-library-application-empty-list>`;
        }

        if (this.visibleApplications.length) {
            return this.renderApps();
        }

        return this.renderNoAppsFound();
    }

    protected renderApplicationStatusOutput() {
        const count = this.visibleApplications.length;
        const { query } = this;

        return guard([count, query], () => {
            let message: string;

            if (query) {
                // We must present the count within the label to ensure that the screen reader
                // considers the update significant enough to read on each change,
                // rather than the on just the first render.
                message = plural(count, {
                    one: (formattedCount) =>
                        msg(str`${formattedCount} application found for "${query}"`, {
                            id: "user.library.application-count.search-result.one",
                        }),
                    other: (formattedCount) =>
                        msg(str`${formattedCount} applications found for "${query}"`, {
                            id: "user.library.application-count.search-result.other",
                        }),
                });
            } else {
                message = plural(count, {
                    one: (formattedCount) =>
                        msg(str`${formattedCount} application available`, {
                            id: "user.library.application-count.available.one",
                        }),
                    other: (formattedCount) =>
                        msg(str`${formattedCount} applications available`, {
                            id: "user.library.application-count.available.other",
                        }),
                });
            }

            return html`<output
                class="sr-only"
                for="application-search-input"
                form="application-search-form"
                aria-live="polite"
            >
                <p>${message}</p>
                <p>
                    ${
                        this.selectedApp
                            ? msg(str`Press Enter to open ${this.selectedApp.name}`, {
                                  id: "user.library.application-count.enter-to-open-hint",
                                  desc: "Screen reader hint to inform the user they can open the selected application by pressing Enter",
                              })
                            : nothing
                    }
                </p>
            </output>`;
        });
    }

    protected override render() {
        const hasApps = this.apps.some(appHasLaunchUrl);

        return html`<div class="pf-c-page__main">
            <div class="pf-c-page__header pf-c-content">
                <h1 class="pf-c-page__title">${msg("Application Dashboard")}</h1>
                ${hasApps ? this.renderViewToggle() : null}
                ${this.searchEnabled ? this.renderSearch() : null}
            </div>
            <main
                ${AKSkipToContent.ref}
                id="main-content"
                class="pf-c-page__main-section"
                aria-label=${msg("Application list")}
            >
                ${this.renderApplicationStatusOutput()} ${this.renderState()}
            </main>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-library-impl": LibraryPage;
    }
}
