/**
 * @file Implementation code for the Bookmark component
 */

import Styles from "./Bookmark.styles";

import { AKElement } from "#elements/Base";

import { html, nothing } from "lit";
import { property } from "lit/decorators.js";

export const bookmarkStates = ["hidden", "marked", "unmarked"] as const;

export type BookmarkState = (typeof bookmarkStates)[number];

const hollowBookmark = html`<!-- © fontawesome. CC-BY-4.0 licensed --><svg
        xmlns="http://www.w3.org/2000/svg"
        data-icon-name="bookmark"
        height="512"
        width="384"
        viewBox="0 0 384 512"
    >
        <path
            d="M336 0H48C21.49 0 0 21.49 0 48v464l192-112 192 112V48c0-26.51-21.49-48-48-48zm0 428.43l-144-84-144 84V54a6 6 0 0 1 6-6h276c3.314 0 6 2.683 6 5.996V428.43z"
        />
    </svg>`;

const solidBookmark = html`<!-- © fontawesome. CC-BY-4.0 licensed --><svg
        xmlns="http://www.w3.org/2000/svg"
        data-icon-name="bookmark"
        height="512"
        width="384"
        viewBox="0 0 384 512"
    >
        <path d="M0 512V48C0 21.49 21.49 0 48 0h288c26.51 0 48 21.49 48 48v464L192 400 0 512z" />
    </svg>`;

/**
 * @element ak-bookmark
 * @summary A bookmark glyph: hollow when unmarked, solid when marked
 *
 * The element only displays state. Behavior (what a click does, where the state comes from)
 * belongs to a subclass; see `ak-ui-bookmark` in the admin sidebar for how we used it.
 *
 * @attr {string} state - "hidden" (default), "marked", or "unmarked"
 *
 * @csspart bookmark - The wrapper around the bookmark glyph
 *
 * See the `Bookmark.root.css` file in this folder for the CSS Custom Properties that
 * control the appearance of this component.
 */
export class Bookmark extends AKElement {
    static readonly styles = [Styles];

    @property({ type: String, reflect: true })
    public state: BookmarkState = "hidden";

    public override render() {
        return this.state === "hidden"
            ? nothing
            : html`<div part="bookmark">
                  ${this.state === "marked" ? solidBookmark : hollowBookmark}
              </div>`;
    }
}
