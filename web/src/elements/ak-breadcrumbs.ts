/**
 * @file Barrel file and default registry ('ak-breadcrumbs') for the Breadcrumbs component
 */

import { akBreadcrumbs } from "./Breadcrumbs/Breadcrumbs.builder";
import { Breadcrumbs, type BreadcrumbItem } from "./Breadcrumbs/Breadcrumbs.component";

export { akBreadcrumbs, Breadcrumbs };
export type { BreadcrumbItem };

customElements.define("ak-breadcrumbs", Breadcrumbs);

declare global {
    interface HTMLElementTagNameMap {
        "ak-breadcrumbs": Breadcrumbs;
    }
}
