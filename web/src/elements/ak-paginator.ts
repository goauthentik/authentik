/**
 * @file Barrel file and default registry ('ak-paginator') for the Paginator component
 */

import {
    toPaginator,
    pageBounds,
    type PaginatorPageBounds,
    type PaginatorState,
} from "./Paginator/bounds";
import { PageChangeEvent } from "./Paginator/events";
import { Paginator } from "./Paginator/Paginator.component";

export { Paginator, PageChangeEvent, toPaginator, pageBounds };
export type { PaginatorPageBounds, PaginatorState };

window.customElements.define("ak-paginator", Paginator);

declare global {
    interface HTMLElementTagNameMap {
        "ak-paginator": Paginator;
    }
}
