/**
 * @file Barrel file and default registry ('ak-bookmark') for the Bookmark component
 */

import { akBookmark, type BookmarkProps } from "./Bookmark/Bookmark.builder";
import { Bookmark, type BookmarkState, bookmarkStates } from "./Bookmark/Bookmark.component";

export { akBookmark, Bookmark, bookmarkStates };
export type { BookmarkProps, BookmarkState };

window.customElements.define("ak-bookmark", Bookmark);

declare global {
    interface HTMLElementTagNameMap {
        "ak-bookmark": Bookmark;
    }
}
