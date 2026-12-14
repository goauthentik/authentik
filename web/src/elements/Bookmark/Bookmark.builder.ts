import type { BookmarkState } from "./Bookmark.component";

import { type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type BookmarkProps = ElementRest & {
    state?: BookmarkState;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-bookmark element
 * @summary Helper function to create a Bookmark component programmatically
 *
 * @see {@link Bookmark} - The underlying web component
 */
export function akBookmark(options: BookmarkProps = {}) {
    const { state, ...rest } = options;

    return html`<ak-bookmark ${spread(rest)} state=${ifDefined(state)}></ak-bookmark>`;
}
