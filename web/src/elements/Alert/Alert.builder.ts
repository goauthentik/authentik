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
export function akAlert(properties: AlertProps, content: SlottedTemplateResult = nothing) {
    const message = typeof content === "string" ? html`<span>${content}</span>` : content;

    return html`<ak-alert ${spread(properties as Spread)}>${message}</ak-alert>`;
}
