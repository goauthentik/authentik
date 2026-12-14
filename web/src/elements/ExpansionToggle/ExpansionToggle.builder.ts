import { type ElementRest } from "#elements/types";
import "#elements/ak-expansion-toggle";

import { spread } from "@open-wc/lit-helpers";

import { html, TemplateResult } from "lit";

export type ExpansionToggleProps = ElementRest & {
    reversed?: boolean;
    expanded?: boolean;
    content?: string | TemplateResult | null;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-expansion-toggle
 *   element
 * @summary Helper function to create an ExpansionToggle component programmatically
 *
 * @see {@link ExpansionToggle} - The underlying web component
 */
export function akExpansionToggle(options: ExpansionToggleProps = {}) {
    const { reversed, expanded, content, ...rest } = options;

    return html`
        <ak-expansion-toggle ${spread(rest)} ?reversed=${reversed} ?expanded=${expanded}
            >${content ? html`<span slot="label">${content}</span>` : null}
        </ak-expansion-toggle>
    `;
}
