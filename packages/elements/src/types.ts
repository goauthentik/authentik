/**
 * @file Types shared by the element builder functions.
 */

import type { nothing, TemplateResult } from "lit";
import type { DirectiveResult } from "lit/directive.js";

/**
 * A convenience type representing the result of a slotted template, i.e.
 *
 * - A string, which will be rendered as text.
 * - A TemplateResult, which will be rendered as HTML.
 * - `nothing` or `null`, which will not be rendered.
 */
export type SlottedTemplateResult =
    | string
    | TemplateResult
    | typeof nothing
    | null
    | DirectiveResult
    | HTMLElement;

export type Spread = { [key: string]: unknown };

/**
 * For builder functions, valid data attributes that can be placed on custom components.
 */

export type DataRecord = {
    [key: `data-${string}`]: string | boolean;
};

/**
 * For builder functions, aria attributes that can be placed on custom components.
 */

export type AriaRecord = {
    [key: `aria-${string}`]: string;
};

/**
 * This may be overkill.
 */

type _ElementRestBase = DataRecord & AriaRecord;

export interface ElementRest extends _ElementRestBase {
    id?: string;
    class?: string;
    style?: string;
    slot?: string;
    title?: string;
    part?: string;
}
