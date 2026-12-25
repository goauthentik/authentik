/**
 * @file Implementation code for the Breadcrumbs component
 */

import styles from "./Breadcrumbs.styles";

import { ifDefined } from "lit-html/directives/if-defined.js";

import { msg } from "@lit/localize";
import { html, LitElement } from "lit";
import { property } from "lit/decorators/property.js";

export interface BreadcrumbItem {
    label: string;
    path: string | null;
}

export function render(entries: BreadcrumbItem[] | null) {
    if (!entries || entries.length === 0) {
        return null;
    }

    const lastIndex = entries.length - 1;

    return html`<nav part="breadcrumbs" aria-label=${msg("Breadcrumbs")}>
        <ol part="list">
            ${entries.map(({ label, path }, index) => {
                const isLast = index === lastIndex;

                return html`<li part="item">
                    ${
                        path && !isLast
                            ? html`<a part="link" href="${path}">${label}</a>`
                            : html`<span aria-current=${ifDefined(isLast ? "page" : undefined)}
                                  >${label}</span
                              >`
                    }
                </li>`;
            })}
        </ol>
    </nav>`;
}

/**
 * @element ak-breadcrumbs
 */
export class Breadcrumbs extends LitElement {
    static readonly styles = [styles];

    @property({ type: Array })
    public entries: BreadcrumbItem[] | null = null;

    public override render() {
        return render(this.entries);
    }
}
