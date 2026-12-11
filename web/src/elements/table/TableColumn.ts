import "#elements/ak-i";
import { TableLike } from "#elements/table/shared";
import { ifPresent } from "#elements/utils/attributes";

import { msg, str } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { classMap } from "lit/directives/class-map.js";

type SortDirection = "ascending" | "descending" | "none" | "other";

function formatSortIndicator(direction: SortDirection): string {
    switch (direction) {
        case "ascending":
            return "control.sort-ascending";
        case "descending":
            return "control.sort-descending";
        default:
            return "action.sort-none";
    }
}

function formatSortDirection(table: TableLike, orderBy?: string | null): SortDirection {
    switch (table.order) {
        case orderBy:
            return "ascending";
        case `-${orderBy}`:
            return "descending";
        default:
            return "none";
    }
}

export type TableColumn = [label: string, orderBy?: string | null, ariaLabel?: string | null];

export interface TableColumnProps {
    label: string;
    ariaLabel?: string | null;
    orderBy?: string | null;
    table: TableLike;
    id?: string;
    columnIndex: number;
}

export function renderTableColumn({
    label,
    ariaLabel,
    orderBy,
    table,
    id,
}: TableColumnProps): TemplateResult {
    const classes = {
        "presentational": !label,
        "pf-c-table__sort": !!orderBy,
        "pf-m-selected": table.order === orderBy || table.order === `-${orderBy}`,
    };

    const sortButtonListener = () => {
        if (!orderBy) return;

        table.order = table.order === orderBy ? `-${orderBy}` : orderBy;
        table.fetch();
    };

    const direction = formatSortDirection(table, orderBy);

    const resolvedLabel = ariaLabel && ariaLabel !== label ? ariaLabel : label;

    const content = orderBy
        ? html` <button
              aria-label=${msg(str`Sort by "${label}"`)}
              class="pf-c-table__button"
              @click=${sortButtonListener}
          >
              <div class="pf-c-table__button-content">
                  <span class="pf-c-table__text">${label}</span>
                  <span class="pf-c-table__sort-indicator">
                      <ak-i icon=${formatSortIndicator(direction)} aria-hidden="true"></ak-i>
                  </span>
              </div>
          </button>`
        : html`${label}`;

    return html`<th
        id=${ifPresent(id)}
        aria-label=${ifPresent(resolvedLabel)}
        scope="col"
        aria-sort=${direction}
        class="${classMap(classes)}"
    >
        ${content}
    </th>`;
}
