import "#elements/ak-divider";
import type { DividerVariant, DividerOrientation } from "./Divider.component";

import { type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type DividerProps = ElementRest & {
    variant?: DividerVariant;
    orientation?: DividerOrientation;
    content?: string | TemplateResult;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-divider element
 * @summary Helper function to create a Divider component programmatically
 *
 * @see {@link Divider} - The underlying web component
 */
export function akDivider(options: DividerProps = {}) {
    const { variant, orientation, content, ...rest } = options;

    // Handle string content by wrapping in a span
    const message = typeof content === "string" ? html`<span>${content.trim()}</span>` : content;

    return html`
        <ak-divider
            ${spread(rest)}
            variant=${ifDefined(variant)}
            orientation=${ifDefined(orientation)}
            >${message}</ak-divider
        >
    `;
}
