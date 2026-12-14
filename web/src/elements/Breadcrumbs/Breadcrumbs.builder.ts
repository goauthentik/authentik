import { BreadcrumbItem } from "#elements/ak-breadcrumbs";
import { type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";

export type BreadcrumbProps = ElementRest & {
    entries?: BreadcrumbItem[];
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-breadcrumbs element
 * @summary Helper function to create a Breadcrumbs component programmatically
 *
 * @see {@link Breadcrumbs} - The underlying web component
 */
export function akBreadcrumbs(options: BreadcrumbProps = {}) {
    const { entries, ...rest } = options;

    return html` <ak-breadcrumbs .entries=${entries ?? []} ${spread(rest)}></ak-breadcrumbs> `;
}
