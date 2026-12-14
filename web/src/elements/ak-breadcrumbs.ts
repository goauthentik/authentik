/**
 * @file Barrel file and default registry ('ak-breadcrumbs') for the Breadcrumbs component
 */

import { akBreadcrumbs, type BreadcrumbsProps } from "./Breadcrumbs/Breadcrumbs.builder";
import { Breadcrumbs, type BreadcrumbItem } from "./Breadcrumbs/Breadcrumbs.component";

export { akBreadcrumbs, Breadcrumbs };
export type { BreadcrumbItem, BreadcrumbsProps };

window.customElements.define("ak-breadcrumbs", Breadcrumbs);

declare global {
    interface HTMLElementTagNameMap {
        "ak-breadcrumbs": Breadcrumbs;
    }
}
