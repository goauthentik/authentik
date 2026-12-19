import "#elements/ak-progress-bar";
import "#elements/EmptyState";
import "#elements/buttons/SpinnerButton/index";
import "#elements/chips/Chip";
import "#elements/chips/ChipGroup";
import "#elements/ak-paginator";
import "#elements/table/TableSearch";
import "#elements/timestamp/ak-timestamp";
import { BaseTableListRequest, TableLike } from "./shared.js";
import { renderTableColumn, TableColumn } from "./TableColumn.js";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFDropdown from "@patternfly/patternfly/components/Dropdown/dropdown.css";
import PFPagination from "@patternfly/patternfly/components/Pagination/pagination.css";
import PFSwitch from "@patternfly/patternfly/components/Switch/switch.css";
import PFTable from "@patternfly/patternfly/components/Table/table.css";
import PFToolbar from "@patternfly/patternfly/components/Toolbar/toolbar.css";
import PFBullseye from "@patternfly/patternfly/layouts/Bullseye/bullseye.css";

import type { NamedEntityElement } from "#common/api/entities";
import type { PaginatedResponse } from "#common/api/responses";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { AKRefreshEvent } from "#common/events";
import { truncateWords } from "#common/strings";
import { plural } from "#common/ui/locale/plurals";
import { GroupResult } from "#common/utils";

import { PageChangeEvent, toPaginator } from "#elements/ak-paginator";
import { AKElement } from "#elements/Base";
import { intersectionObserver } from "#elements/decorators/intersection-observer";
import {
    isTransclusionParentElement,
    type TransclusionChildElement,
    TransclusionChildSymbol,
} from "#elements/dialogs/shared";
import { WithSession } from "#elements/mixins/session";
import { getSearchParam, updateSearchParams } from "#elements/router/core/search-params";
import { AKTableRefreshEvent } from "#elements/table/events";
import Styles from "#elements/table/Table.css";
import { TableSearchForm } from "#elements/table/TableSearch";
import { SlottedTemplateResult } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";
import { FitCountController } from "#elements/utils/fit";
import { isInteractiveElement } from "#elements/utils/interactivity";
import { isEventTargetingListener } from "#elements/utils/pointer";
import { dateProperty } from "#elements/utils/properties";

import { ConsoleLogger, Logger } from "#logger/browser";
import AKFadeIn from "#styles/authentik/components/Modifiers/fade-in.css";

import { kebabCase } from "change-case";

import { msg, str } from "@lit/localize";
import { CSSResult, html, nothing, PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { guard } from "lit/directives/guard.js";
import { createRef, ref } from "lit/directives/ref.js";

export * from "./shared.js";
export * from "./TableColumn.js";

export type { PaginatedResponse };

export function hasPrimaryKey<T extends string | number = string | number>(
    item: object,
): item is { pk: T } {
    return Object.hasOwn(item, "pk");
}

/**
 * An instance of a Table component.
 *
 * This is necessary to work around limitations in Lit's typing system
 * not recognizing abstract properties.
 */
export type TableInstance = InstanceType<typeof Table> & {
    columns: TableColumn[];
};

export type RowType =
    | SlottedTemplateResult
    | [template: SlottedTemplateResult, options: ColumnOptions];

export interface ColumnOptions {
    style?: string;
}

export interface PaginatorOptions {
    compact?: boolean;
}

/**
 * A base table component that handles fetching, pagination, selection, and grouping of data.
 *
 * @template T The type of the items to display in the table.
 * @template D An optional `toJSON()` result type.
 */
// Dev-only guard: warns when two connected searchable tables claim the same
// search parameter on one document (they would clobber each other's `?q=`).
const connectedSearchParams = new Map<string, number>();

function registerSearchParam(param: string): void {
    if (process.env.NODE_ENV === "production") {
        return;
    }

    const next = (connectedSearchParams.get(param) ?? 0) + 1;

    connectedSearchParams.set(param, next);

    if (next > 1) {
        console.warn(
            `Multiple connected tables share the search parameter "${param}". ` +
                `Set a distinct \`search-param\` on all but one.`,
        );
    }
}

function unregisterSearchParam(param: string): void {
    if (process.env.NODE_ENV === "production") {
        return;
    }

    const next = (connectedSearchParams.get(param) ?? 1) - 1;

    if (next <= 0) {
        connectedSearchParams.delete(param);
    } else {
        connectedSearchParams.set(param, next);
    }
}

export abstract class Table<T extends object, D = T>
    extends WithSession(AKElement)
    implements TableLike, TransclusionChildElement
{
    declare ["constructor"]: NamedEntityElement;

    static styles: CSSResult[] = [
        PFTable,
        PFBullseye,
        PFButton,
        PFSwitch,
        PFToolbar,
        PFDropdown,
        PFPagination,
        AKFadeIn,
        Styles,
    ];

    public static verboseName: string = msg("Object");
    public static verboseNamePlural: string = msg("Objects");

    public [TransclusionChildSymbol] = true;

    //#region Abstract members

    /**
     * The API endpoint to fetch data from.
     *
     * @abstract
     */
    protected abstract apiEndpoint(): Promise<PaginatedResponse<T>>;

    /**
     * The columns to display in the table.
     *
     * @abstract
     */
    protected abstract columns: TableColumn[];

    /**
     * Render a row for a given item.
     *
     * @abstract
     */
    protected abstract row(item: T): RowType[];

    //#endregion

    //#region Protected Properties

    #verboseName: string | null = null;

    /**
     * Optional singular label for the type of entity this form creates/edits.
     *
     * Overrides the static `verboseName` property for this instance.
     */
    @property({ type: String, attribute: "verbose-name" })
    public set verboseName(value: string | null) {
        this.#verboseName = value;

        if (isTransclusionParentElement(this.parentElement)) {
            this.parentElement.slottedElementUpdatedAt = new Date();
        }
    }

    public get verboseName(): string | null {
        return this.#verboseName || this.constructor.verboseName || null;
    }

    #verboseNamePlural: string | null = null;

    /**
     * Optional plural label for the type of entity this form creates/edits.
     *
     * Overrides the static `verboseNamePlural` property for this instance.
     */
    @property({ type: String, attribute: "verbose-name-plural" })
    public set verboseNamePlural(value: string | null) {
        this.#verboseNamePlural = value;

        if (isTransclusionParentElement(this.parentElement)) {
            this.parentElement.slottedElementUpdatedAt = new Date();
        }
    }

    public get verboseNamePlural(): string | null {
        return this.#verboseNamePlural || this.constructor.verboseNamePlural || null;
    }

    /**
     * An optional message to display when the table is empty and no search is applied.
     * If not provided, a default message will be used.
     */
    protected emptyStateMessage: string | null = null;

    /**
     * Whether the table is currently fetching data.
     */
    @state()
    protected loading = false;

    /**
     * A timestamp of the last attempt to refresh the table data.
     */
    @property(dateProperty)
    public lastRefreshedAt: Date | null = null;

    /**
     * Logger instance for this table.
     */
    protected logger: Logger;

    /**
     * A cached grouping of the last fetched results.
     *
     * @see {@linkcode Table.fetch}
     */
    @state()
    protected groups: GroupResult<T>[] = [];

    @state()
    protected expandedElements = new Set<string | number>();

    @state()
    protected error: APIError | null = null;

    //#endregion

    //#region Private Members

    /**
     * The total number of defined and additional columns in the table.
     */
    @state()
    protected columnCount = 0;

    #columnIDs = new WeakMap<TableColumn, string>();

    #synchronizeColumnProperties() {
        let nextColumnCount = this.columns.length;

        if (this.checkbox) nextColumnCount += 1;

        if (this.expandable) nextColumnCount += 1;

        this.columnCount = nextColumnCount;

        for (const column of this.columns) {
            const [label] = column;

            if (!label) continue;

            const columnName = kebabCase(label);
            this.#columnIDs.set(column, columnName);
        }
    }

    /**
     * Timestamp of when a fetch was requested, but deferred due to the table not being visible.
     */
    #deferredRefreshRequestAt: Date | null = null;

    #synchronizeRefreshSchedule(): Promise<void> {
        if (!this.visible) {
            return Promise.resolve();
        }

        if (!this.#deferredRefreshRequestAt) {
            return Promise.resolve();
        }

        return this.fetch();
    }

    readonly #pageParam: string;

    /**
     * A mapping of the current items to their respective identifiers.
     */
    #itemKeys = new WeakMap<T, string | number>();

    //#endregion

    @property({ type: Boolean })
    public supportsQL: boolean = false;

    //#region Public Properties

    @property({ type: String })
    public toolbarLabel: string | null = null;

    @property({ type: String })
    public label: string | null = null;

    /**
     * The name of the form, used for JSON serialization.
     */
    @property({ type: String, useDefault: true })
    public name: string | null = null;

    @property({ attribute: false })
    public data: PaginatedResponse<T> | null = null;

    @property({ type: Number, useDefault: true })
    public page = 1;

    /**
     * Method to convert an object into a string or number as a unique key the table can use to
     * communicate objects back to client code. Provide or override when <T>.pk exists but may not
     * be unique.
     */
    @property({ type: Object })
    public makeItemKey = (i: T) => (hasPrimaryKey(i) ? i.pk : JSON.stringify(i));

    /**
     * Set if your `selectedElements` use of the selection box is to enable bulk-delete,
     * so that stale data is cleared out when the API returns a new list minus the deleted entries.
     *
     * @property
     */
    @property({ attribute: "clear-on-refresh", type: Boolean, reflect: true })
    public clearOnRefresh = false;

    @property({ type: String })
    public order?: string;

    @property({ type: String, attribute: false })
    public search?: string;

    @property({ type: Boolean })
    public checkbox = false;

    @property({ type: Boolean })
    public radioSelect = false;

    @property({ type: Boolean })
    public checkboxChip = false;

    @property({ type: String, attribute: "display-box", reflect: true, useDefault: true })
    public displayBox: "contents" | "block" = "block";

    /**
     * Whether the table is visible in the viewport.
     */
    @intersectionObserver()
    public visible = false;

    /**
     * A mapping of item keys to selected items.
     */
    @property({ attribute: false })
    public selectedMap = new Map<string | number, T>();

    public get selectedElements(): T[] {
        return Array.from(this.selectedMap.values());
    }

    @property({ type: Boolean })
    public paginated = true;

    @property({ type: Boolean })
    public expandable = false;

    /**
     * Size each page to the rows that fit the table's height, instead of the configured page size.
     */
    @property({ type: Boolean, attribute: "fit-rows", reflect: true })
    public fitRows = false;

    /**
     * The rows that fit the table's height, once measured.
     *
     * @see {@linkcode fitRows}
     */
    protected fittedPageSize: number | null = null;

    protected fit = new FitCountController(this, {
        container: () =>
            this.fitRows ? this.renderRoot.querySelector("[part='table-container']") : null,
        itemSize: () => {
            const rows = this.renderRoot.querySelectorAll("tbody tr[aria-selected]");

            return Math.max(56, ...Array.from(rows, (row) => row.getBoundingClientRect().height));
        },
        reserved: () => this.renderRoot.querySelector("thead")?.getBoundingClientRect().height ?? 0,
        max: 100,
        onChange: (count) => {
            if (count === this.fittedPageSize) return;

            this.fittedPageSize = count;
            this.page = 1;
            this.fetch();
        },
    });

    @property({ type: String, attribute: "row-class" })
    public rowClassNames = `${this.checkbox || this.expandable ? "pf-m-hoverable" : ""}`;

    @property({ type: String, attribute: "search-label" })
    public searchLabel: string | null = null;

    @property({ type: String, attribute: "search-placeholder" })
    public searchPlaceholder: string | null = null;

    /**
     * The search parameter this table's search and page are serialized to.
     *
     * This is used to synchronize the table's state with the URL,
     * allowing for deep-linking and back/forward navigation.
     */
    @property({ type: String, attribute: "search-param" })
    public searchParam: string | null = null;

    //#endregion

    //#region Public methods

    /**
     * An overridable method to convert selected items to a custom JSON format,
     * for example when used in a modal with a confirm button.
     *
     * By default, it returns the selected elements as an array, but it can be customized to return
     * any data structure needed.
     */
    public toJSON(): D[] {
        return this.selectedElements as unknown as D[];
    }

    public clearSearch = () => {
        this.data = null;
        this.searchInputRef.value?.reset();
        this.requestUpdate("search");

        return this.fetch();
    };

    /**
     * An overridable method for formatting the empty state message when no objects are found.
     */
    public formatEmptyStateMessage(): string {
        if (this.searchEnabled && this.search) {
            const singularNoun = this.verboseName?.toLocaleLowerCase() || msg("object");

            return msg(str`No ${singularNoun} matches "${truncateWords(this.search, 50)}"`, {
                id: "table.emptyState.search",
                desc: "Empty state message when no objects match the search query, where the entity singular is interpolated, followed by the search query truncated to 50 characters.",
            });
        }

        if (this.emptyStateMessage) {
            return this.emptyStateMessage;
        }

        const pluralNoun = this.verboseNamePlural?.toLocaleLowerCase() || msg("objects");

        return msg(str`No ${pluralNoun} found.`, {
            id: "table.emptyState.default",
            desc: "Empty state message when no objects are found, where the entity plural is interpolated.",
        });
    }

    public formatSearchPlaceholder(): string {
        if (this.searchPlaceholder) {
            return this.searchPlaceholder;
        }

        const pluralNoun = this.verboseNamePlural?.toLocaleLowerCase() || msg("objects");

        return msg(str`Search for ${pluralNoun}...`, {
            id: "table.search.placeholder",
            desc: "Placeholder text for the search input, where the entity plural is interpolated.",
        });
    }

    //#endregion

    //#region Lifecycle

    protected selectAllCheckboxRef = createRef<HTMLInputElement>();
    protected searchInputRef = createRef<TableSearchForm>();

    protected refreshListener = (event?: Event) => {
        this.logger.debug("Received refresh event:", event);

        return this.fetch().then(() => {
            this.dispatchEvent(new AKTableRefreshEvent(this));
        });
    };

    constructor() {
        super();

        const { localName } = this;

        this.#pageParam = `${localName}-page`;

        this.logger = ConsoleLogger.prefix(localName);
    }

    public override connectedCallback(): void {
        super.connectedCallback();

        this.addEventListener(AKRefreshEvent.eventName, this.refreshListener);
        window.addEventListener("submit", this.refreshListener);

        if (this.searchParam) {
            this.page = getSearchParam(this.#pageParam, 1);

            if (this.searchEnabled) {
                this.search = getSearchParam(this.searchParam, "");
                registerSearchParam(this.searchParam);
            }
        }

        // Use `fetch()` rather than `#synchronizeRefreshSchedule()` here: the
        // latter only flushes a *previously deferred* refresh and would no-op
        // when a parent (e.g. `AKModal`) has already forced `visible = true`
        // before the first update cycle, leaving the table empty on open.
        this.fetch();
    }

    public override disconnectedCallback(): void {
        super.disconnectedCallback();
        this.removeEventListener(AKRefreshEvent.eventName, this.refreshListener);
        window.removeEventListener("submit", this.refreshListener);

        if (this.searchEnabled && this.searchParam) {
            unregisterSearchParam(this.searchParam);
        }
    }

    protected override willUpdate(changedProperties: PropertyValues<this>): void {
        super.willUpdate(changedProperties);

        const { searchParam } = this;

        if (!searchParam || !isInteractiveElement(this)) {
            return;
        }

        if (changedProperties.has("page")) {
            updateSearchParams({
                [this.#pageParam]: this.page === 1 ? null : this.page,
            });
        }

        if (changedProperties.has("search")) {
            updateSearchParams({
                [searchParam]: this.search,
            });
        }
    }

    protected override updated(changedProperties: PropertyValues<this>): void {
        super.updated(changedProperties);

        if (
            (changedProperties as PropertyValues<TableInstance>).has("columns") ||
            changedProperties.has("checkbox") ||
            changedProperties.has("expandable")
        ) {
            this.#synchronizeColumnProperties();
        }

        if (changedProperties.has("visible") && this.hasUpdated) {
            this.#synchronizeRefreshSchedule();
        }
    }

    //#endregion

    protected async defaultEndpointConfig(): Promise<BaseTableListRequest> {
        return {
            ordering: this.order,
            page: this.page,
            pageSize: this.fittedPageSize ?? this.uiConfig.pagination.perPage,
            search: this.searchEnabled ? this.search || "" : undefined,
        };
    }

    /**
     * The fetch currently in flight, if any.
     */
    #inFlightFetch: Promise<void> | null = null;

    /**
     * A fetch requested while another was in flight, run once that one settles.
     */
    #queuedFetch: Promise<void> | null = null;

    /**
     * Fetch data from the API endpoint.
     *
     * @see {@linkcode apiEndpoint}
     * @todo Make this protected.
     */
    public async fetch(): Promise<void> {
        if (!this.visible) {
            if (this.#deferredRefreshRequestAt) {
                this.logger.debug("Skipping fetch; already scheduled");

                return Promise.resolve();
            }

            this.logger.debug("Scheduling fetch for when table becomes visible");
            this.#deferredRefreshRequestAt = new Date();

            return Promise.resolve();
        }

        if (this.#inFlightFetch) {
            // Rerun with the latest parameters, e.g. a search typed during the first load.
            this.#queuedFetch ??= this.#inFlightFetch.then(() => {
                this.#queuedFetch = null;

                return this.fetch();
            });

            return this.#queuedFetch;
        }

        this.loading = true;

        this.#inFlightFetch = this.apiEndpoint()
            .then((data) => {
                this.data = data;
                this.error = null;

                this.groups = this.groupBy(this.data.results);

                this.page = this.data.pagination.current;
                const nextExpanded = new Set<string | number>();

                for (const result of data.results) {
                    const itemKey = this.makeItemKey(result);
                    this.#itemKeys.set(result, itemKey);

                    if (this.expandedElements.has(itemKey)) {
                        nextExpanded.add(itemKey);
                    }
                }

                this.expandedElements = nextExpanded;

                if (this.clearOnRefresh) {
                    if (this.selectedMap.size) {
                        this.selectedMap = new Map();

                        const selectAllCheckbox = this.selectAllCheckboxRef.value;

                        if (selectAllCheckbox) {
                            selectAllCheckbox.checked = false;
                            selectAllCheckbox.indeterminate = false;
                        }
                    }

                    this.requestUpdate();
                }
            })
            .catch(async (error: unknown) => {
                this.error = await parseAPIResponseError(error);
            })
            .finally(() => {
                this.#inFlightFetch = null;
                this.loading = false;
                this.lastRefreshedAt = new Date();
                this.#deferredRefreshRequestAt = null;
                this.requestUpdate();
            });

        return this.#inFlightFetch;
    }

    //#region Render

    protected renderLoading(): SlottedTemplateResult {
        return guard(
            [this.loading, this.columnCount],
            () =>
                html`<tr role="presentation" class="ak-fade-in ak-m-delayed">
                    <td role="presentation" colspan=${this.columnCount}>
                        <div class="pf-l-bullseye">
                            <ak-empty-state default-label></ak-empty-state>
                        </div>
                    </td>
                </tr>`,
        );
    }

    protected renderEmpty(inner?: SlottedTemplateResult): SlottedTemplateResult {
        return html`<tr role="presentation">
            <td role="presentation" colspan=${this.columnCount}>
                <div class="pf-l-bullseye">
                    ${
                        inner ??
                        html`<ak-empty-state
                            ><span>${this.formatEmptyStateMessage()}</span>
                            <div slot="primary">${this.renderObjectCreate()}</div>
                        </ak-empty-state>`
                    }
                </div>
            </td>
        </tr>`;
    }

    /**
     * Render the create object button.
     *
     * @abstract
     */
    protected renderObjectCreate(): SlottedTemplateResult {
        return nothing;
    }

    /**
     * Render the error state.
     *
     * @abstract
     */
    protected renderError(): SlottedTemplateResult {
        if (!this.error) return nothing;

        return html`<ak-empty-state icon="fa-ban"
            ><span>${msg("Failed to fetch objects.")}</span>
            <div slot="body">${pluckErrorDetail(this.error)}</div>
        </ak-empty-state>`;
    }

    //#region Rows

    /**
     * An overridable event listener when a row is clicked.
     *
     * @abstract
     * @bound
     */
    protected rowClickListener(item: T, event?: InputEvent | PointerEvent): void {
        if (event?.defaultPrevented) {
            return;
        }

        if (isEventTargetingListener(event)) {
            return;
        }

        if (this.expandable) {
            const itemKey = this.#itemKeys.get(item);

            return this.#toggleExpansion(itemKey, event);
        }

        this.#selectItemListener(item, event);
    }

    /**
     * Render a row for a given item.
     *
     * @param item The item to render.
     */
    protected rowLabel(item: T): string | null {
        const name = "name" in item && typeof item.name === "string" ? item.name.trim() : null;

        return name || null;
    }

    private renderRows(): SlottedTemplateResult | SlottedTemplateResult[] {
        if (this.error) {
            return this.renderEmpty(this.renderError());
        }

        // No response yet, including while the first fetch is deferred until the table is visible.
        if (this.data === null) {
            return this.renderLoading();
        }

        if (!this.data?.pagination.count) {
            return this.renderEmpty();
        }

        if (this.groups.length === 1) {
            const [firstGroup] = this.groups;
            const [groupKey, groupItems] = firstGroup;

            if (!groupKey) {
                return html`<tbody>
                    ${groupItems.map((item, itemIndex) =>
                        this.#renderRowGroupItem(item, itemIndex, groupItems, 0),
                    )}
                </tbody>`;
            }
        }

        return this.groups.map(([groupName, items], groupIndex) => {
            const groupHeaderID = `table-group-${groupIndex}`;

            return html`<thead>
                    <tr>
                        <th id=${groupHeaderID} scope="colgroup" colspan=${this.columnCount}>
                            ${groupName}
                        </th>
                    </tr>
                </thead>
                <tbody>
                    ${items.map((item, itemIndex) =>
                        this.#renderRowGroupItem(item, itemIndex, items, groupIndex),
                    )}
                </tbody>`;
        });
    }

    //#region Expansion

    protected renderExpanded?(item: T): SlottedTemplateResult;

    #toggleExpansion = (itemKey?: string | number, event?: PointerEvent | InputEvent) => {
        // An unlikely scenario but possible if items shift between fetches
        if (typeof itemKey === "undefined") return;

        event?.stopPropagation();

        const currentTarget = event?.currentTarget as HTMLElement | null;

        if (this.expandedElements.has(itemKey)) {
            this.expandedElements.delete(itemKey);
        } else {
            this.expandedElements.add(itemKey);

            requestAnimationFrame(() => {
                currentTarget?.scrollIntoView({
                    behavior: "smooth",
                    block: "center",
                });
            });
        }

        // Lit isn't aware of stateful properties,
        // so we need to request an update.
        this.requestUpdate("expandedElements");
    };

    #selectItemListener(item: T, event?: InputEvent | PointerEvent) {
        const { target } = event ?? {};

        const itemKey = this.#itemKeys.get(item);
        const selected = !!(itemKey && this.selectedMap.has(itemKey));
        let checked: boolean;

        if (target instanceof HTMLInputElement) {
            checked = target.checked;
        } else {
            checked = !selected;
        }

        if ((checked && selected) || !(checked || selected)) {
            return;
        }

        event?.stopPropagation();
        event?.preventDefault();

        if (itemKey) {
            if (checked) {
                this.selectedMap.set(itemKey, item);
            } else {
                this.selectedMap.delete(itemKey);
            }

            this.requestUpdate("selectedMap");
        }

        const selectAllCheckbox = this.selectAllCheckboxRef.value;
        const pageItemCount = this.data?.results?.length ?? 0;
        const selectedCount = this.selectedMap.size;

        if (selectAllCheckbox) {
            selectAllCheckbox.checked = pageItemCount !== 0 && selectedCount !== 0;
            selectAllCheckbox.indeterminate = selectedCount !== 0 && selectedCount < pageItemCount;
        }
    }

    //#region Grouping

    protected groupBy(items: T[]): GroupResult<T>[] {
        return [["", items]];
    }

    #renderRowGroupItem(
        item: T,
        rowIndex: number,
        _items: T[],
        groupIndex: number,
    ): SlottedTemplateResult {
        const groupHeaderID = this.groups.length > 1 ? `table-group-${groupIndex}` : null;

        const itemKey = this.#itemKeys.get(item);
        const expanded = !!(itemKey && this.expandedElements.has(itemKey));
        const selected = !!(itemKey && this.selectedMap.has(itemKey));

        const memoizedCheckbox = guard([this.checkbox, item, selected], () => {
            if (!this.checkbox) {
                return nothing;
            }

            const rowLabel = this.rowLabel(item) || `#${rowIndex + 1}`;
            const selectItem = this.#selectItemListener.bind(this, item);

            return html`<td class="pf-c-table__check" role="presentation" @click=${selectItem}>
                <label aria-label="${msg(str`Select "${rowLabel}" row`)}"
                    ><input
                        type="checkbox"
                        .checked=${selected}
                        @input=${selectItem}
                        @click=${(event: PointerEvent) => event.stopPropagation()}
                /></label>
            </td>`;
        });

        const memoizedExpansion = guard([this.expandable, itemKey, expanded], () => {
            if (!this.expandable) {
                return nothing;
            }

            const expandItem = this.#toggleExpansion.bind(this, itemKey);

            return html`<td
                class="pf-c-table__toggle pf-m-pressable"
                role="presentation"
                @click=${expandItem}
            >
                <button
                    class="pf-c-button pf-m-plain ${classMap({
                        "pf-m-expanded": expanded,
                    })}"
                    @click=${expandItem}
                    aria-label=${expanded ? msg("Collapse row") : msg("Expand row")}
                    aria-expanded=${expanded ? "true" : "false"}
                >
                    <div class="pf-c-table__toggle-icon">
                        &nbsp;<i class="fas fa-angle-down" aria-hidden="true"></i>&nbsp;
                    </div>
                </button>
            </td>`;
        });

        let expansionContent: SlottedTemplateResult = nothing;

        if (this.expandable && expanded) {
            if (!this.renderExpanded) {
                throw new TypeError("Expandable is enabled but renderExpanded is not overridden!");
            }

            expansionContent = html`<tr
                class="pf-c-table__expandable-row ${classMap({
                    "pf-m-expanded": expanded,
                })}"
            >
                <td colspan=${this.columnCount}>
                    <div class="pf-c-table__expandable-row-content">
                        ${this.renderExpanded(item)}
                    </div>
                </td>
            </tr>`;
        }

        return html`
            <tr aria-selected=${selected ? "true" : "false"} class="${this.rowClassNames}">
                ${memoizedCheckbox} ${memoizedExpansion}
                ${this.row(item).map((cell, columnIndex) => {
                    const columnID = this.#columnIDs.get(this.columns[columnIndex]);

                    const headers = groupHeaderID
                        ? `${groupHeaderID} ${columnID}`.trim()
                        : columnID;

                    let cellTemplate: SlottedTemplateResult;
                    let cellOptions: ColumnOptions = {};

                    if (Array.isArray(cell)) {
                        [cellTemplate, cellOptions] = cell;
                    } else {
                        cellTemplate = cell;
                    }

                    return html`<td
                        @click=${this.rowClickListener.bind(this, item)}
                        class=${ifPresent(!columnID, "presentational")}
                        headers=${ifPresent(headers)}
                        style="${ifPresent(cellOptions.style)}"
                    >
                        ${cellTemplate}
                    </td>`;
                })}
            </tr>
            ${expansionContent}
        `;
    }

    //#endregion

    //#region Toolbar

    protected renderToolbar(): SlottedTemplateResult {
        return html`${this.renderObjectCreate()}
            <ak-spinner-button .callAction=${this.refreshListener} class="pf-m-secondary">
                ${msg("Refresh")}</ak-spinner-button
            >`;
    }

    protected renderToolbarSelected(): SlottedTemplateResult {
        return nothing;
    }

    protected renderToolbarAfter?(): SlottedTemplateResult;

    protected renderToolbarContainer(): SlottedTemplateResult {
        const label = this.toolbarLabel ?? msg(str`${this.label ?? "Table"} actions`);

        // We need to conditionally render the primary toolbar section
        // to avoid an empty container which applies a gap unnecessarily.
        // This may happen when a table toolbar has an unusual markup,
        // such as in the Recent Events card.

        const primaryToolbar: SlottedTemplateResult[] = [];

        if (this.searchEnabled) {
            primaryToolbar.push(this.renderSearch());
        }

        if (this.renderToolbarAfter) {
            primaryToolbar.push(
                html`<div class="pf-c-toolbar__group" part="toolbar-after">
                    ${this.renderToolbarAfter()}
                </div>`,
            );
        }

        return html`<header
            class="pf-c-toolbar"
            role="toolbar"
            aria-label="${label}"
            part="toolbar"
        >
            ${
                primaryToolbar.length
                    ? html`<div class="pf-c-toolbar__content" part="toolbar-primary">
                          ${primaryToolbar}
                      </div>`
                    : nothing
            }

            <div class="pf-c-toolbar__content" part="toolbar-secondary">
                <div class="pf-c-toolbar__group">
                    ${this.renderToolbar()} ${this.renderToolbarSelected()}
                </div>
                ${this.renderTablePagination({ compact: true })}
            </div>
        </header>`;
    }

    //#endregion

    //#region Search

    #searchListener = (value: string) => {
        this.search = value;
        this.page = 1;

        return this.fetch();
    };

    /**
     * Whether the search input should be rendered.
     */
    protected searchEnabled = false;

    protected renderSearch(): SlottedTemplateResult {
        if (!this.searchEnabled) {
            return nothing;
        }

        return html`<ak-table-search
            ${ref(this.searchInputRef)}
            exportparts="input:toolbar-search-input"
            class="pf-c-toolbar__item pf-m-search-filter ${this.supportsQL ? "ql" : ""}"
            part="toolbar-search"
            .defaultValue=${this.search}
            label=${ifPresent(this.searchLabel)}
            placeholder=${ifPresent(this.formatSearchPlaceholder())}
            .onSearch=${this.#searchListener}
            .supportsQL=${this.supportsQL}
            .apiResponse=${this.data}
        ></ak-table-search>`;
    }

    //#endregion

    //#region Chips

    #synchronizeCheckboxAll = () => {
        const checkbox = this.selectAllCheckboxRef.value;

        if (!checkbox) return;

        checkbox.indeterminate = false;

        const nextSelected = new Map<string | number, T>();

        if (checkbox.checked) {
            const items = this.data?.results || [];

            for (const item of items) {
                const itemKey = this.#itemKeys.get(item);

                if (itemKey) {
                    nextSelected.set(itemKey, item);
                }
            }
        }

        this.selectedMap = nextSelected;
    };

    /**
     * The checkbox on the table header row that allows the user to
     * "activate all on this page,"
     * "deactivate all on this page" with a single click.
     */
    renderAllOnThisPageCheckbox(): SlottedTemplateResult {
        const selectedCount = this.selectedMap.size;
        const pageItemCount = this.data?.results?.length ?? 0;

        const checked = pageItemCount !== 0 && selectedCount === pageItemCount;

        const indeterminate =
            pageItemCount !== 0 && selectedCount !== 0 && selectedCount < pageItemCount;

        return html`<th class="pf-c-table__check" role="presentation">
            <input
                ${ref(this.selectAllCheckboxRef)}
                name="select-all"
                type="checkbox"
                aria-label=${plural(selectedCount, {
                    one: (formattedCount) =>
                        msg(
                            str`Select all rows on page (${formattedCount} of ${pageItemCount} selected)`,
                            {
                                id: "table.select-all.aria-label.one",
                            },
                        ),
                    other: (formattedCount) =>
                        msg(
                            str`Select all rows on page (${formattedCount} of ${pageItemCount} selected)`,
                            {
                                id: "table.select-all.aria-label.other",
                            },
                        ),
                })}
                .indeterminate=${indeterminate}
                .checked=${checked}
                @input=${this.#synchronizeCheckboxAll}
            />
        </th>`;
    }

    /**
     * For very large tables where the user is selecting a limited number of entries,
     * we provide a chip-based subtable at the top that shows the list of selected entries.
     *
     * Long text result in ellipsized chips, which is sub-optimal.
     */
    protected renderSelectedChip(_item: T): SlottedTemplateResult {
        // Override this for chip-based displays
        return nothing;
    }

    get needChipGroup() {
        return this.checkbox && this.checkboxChip;
    }

    protected renderChipGroup(): SlottedTemplateResult {
        return html`<ak-chip-group
            exportparts="chip-group:selected-chip-group"
            class="selected-chips"
        >
            ${Array.from(this.selectedMap.values(), (item) => {
                return html`<ak-chip exportparts="chip:selected-chip"
                    >${this.renderSelectedChip(item)}</ak-chip
                >`;
            })}
        </ak-chip-group>`;
    }

    onPageChange({ page }: PageChangeEvent) {
        this.page = page;
        this.fetch();
    }

    /**
     * A simple pagination display, shown at both the top and bottom of the page.
     */
    protected renderTablePagination(
        options: PaginatorOptions = { compact: false },
    ): SlottedTemplateResult {
        if (!this.paginated || !this.data || this.data?.pagination.totalPages < 2) {
            return nothing;
        }

        const { compact } = options;
        const { itemCount, itemsPerPage, page } = toPaginator(this.data?.pagination);

        return html`<ak-paginator
            class="pf-c-toolbar__item pf-m-pagination"
            ?compact=${Boolean(compact)}
            ?disabled=${this.loading}
            label=${ifPresent(this.label)}
            item-count=${itemCount}
            items-per-page=${itemsPerPage}
            page=${page}
            @ak-page-changed=${this.onPageChange}
        ></ak-paginator>`;
    }

    protected renderLoadingBar(): SlottedTemplateResult {
        return guard([this.loading, this.label], () => {
            if (!this.loading) return nothing;

            return html`<ak-progress-bar
                indeterminate
                ?inert=${!this.loading}
                label=${msg(str`Loading ${this.label ?? "table"} data`, {
                    id: "table-loading-bar-label",
                    desc: "Label for progress bar shown when table data is loading",
                })}
            ></ak-progress-bar>`;
        });
    }

    protected renderTable(): SlottedTemplateResult {
        const totalItemCount = this.data?.pagination.count ?? -1;

        const renderBottomPagination = () =>
            html`<div class="pf-c-pagination pf-m-bottom" part="pagination-bottom">
                <ak-timestamp .timestamp=${this.lastRefreshedAt} refresh>
                    ${msg("Last refreshed")}
                </ak-timestamp>
                ${this.renderTablePagination()}
            </div>`;

        return html`${this.renderLoadingBar()}${
                this.needChipGroup ? this.renderChipGroup() : nothing
            }
            ${this.renderToolbarContainer()}
            <div part="table-container">
                <table
                    part="table"
                    aria-live="polite"
                    aria-busy=${this.loading ? "true" : "false"}
                    aria-label=${this.label ? msg(str`${this.label} table`) : msg("Table content")}
                    aria-rowcount=${totalItemCount}
                    class="pf-c-table pf-m-compact pf-m-grid-md pf-m-expandable"
                >
                    <thead aria-label=${msg("Column actions")}>
                        <tr class="pf-c-table__header-row">
                            ${this.checkbox ? this.renderAllOnThisPageCheckbox() : nothing}
                            ${
                                this.expandable
                                    ? html`<th
                                          class="pf-c-table__toggle pf-m-pressable"
                                          aria-hidden="true"
                                      ></th>`
                                    : nothing
                            }
                            ${this.columns.map((column, idx) => {
                                const [label, orderBy, ariaLabel] = column;
                                const columnID = this.#columnIDs.get(column) ?? `column-${idx}`;

                                return renderTableColumn({
                                    label,
                                    id: columnID,
                                    ariaLabel,
                                    orderBy,
                                    table: this,
                                    columnIndex: idx,
                                });
                            })}
                        </tr>
                    </thead>
                    ${this.renderRows()}
                </table>
            </div>
            ${guard([this.paginated, this.lastRefreshedAt], renderBottomPagination)}`;
    }

    protected override render(): SlottedTemplateResult {
        return this.renderTable();
    }
}
