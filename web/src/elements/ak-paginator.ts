/**
 * @file Barrel file and default registry ('ak-paginator') for the Paginator component
 */

import { toPaginator, pageBounds, PaginatorPageBounds, PaginatorState } from "./Paginator/bounds";
import { PageChangeEvent } from "./Paginator/events";
import { Paginator } from "./Paginator/Paginator.component";

export {
    Paginator,
    PageChangeEvent,
    toPaginator,
    pageBounds,
    type PaginatorPageBounds,
    type PaginatorState,
};

customElements.define("ak-paginator", Paginator);

declare global {
    interface HTMLElementTagNameMap {
        "ak-paginator": Paginator;
    }
}
