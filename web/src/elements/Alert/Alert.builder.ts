import type { Level, Levels } from "./Alert.component";

import { type SlottedTemplateResult, type Spread } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, nothing } from "lit";

export interface AlertProps {
    inline?: boolean;
    plain?: boolean;
    icon?: string;
    level?: Level | Levels;
}

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-alert element
 * @summary Helper function to create an Alert component programmatically
 *
 * @see {@link Alert} - The underlying web component
 */
export function akAlert(
    { inline, plain, ...properties }: AlertProps,
    content: SlottedTemplateResult = nothing,
) {
    const message = typeof content === "string" ? html`<span>${content}</span>` : content;
    // `?` prefix: spread() would otherwise stringify `false` to an attribute that still matches.
    const attributes: Spread = { ...properties, "?inline": inline, "?plain": plain };

    return html`<ak-alert ${spread(attributes)}>${message}</ak-alert>`;
}
