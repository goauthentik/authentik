import "#elements/ak-bookmark";
import { akBookmark, type Bookmark, type BookmarkProps } from "#elements/ak-bookmark";

import { afterEach, describe, expect, it } from "vitest";

import { render } from "lit";

async function mount(options: BookmarkProps = {}): Promise<Bookmark> {
    const host = document.createElement("div");
    document.body.append(host);
    render(akBookmark(options), host);

    const bookmark = host.querySelector("ak-bookmark")!;
    await bookmark.updateComplete;

    return bookmark;
}

const glyph = (bookmark: Bookmark) => bookmark.shadowRoot!.querySelector('[part="bookmark"]');

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-bookmark", () => {
    it("renders nothing and reflects 'hidden' by default", async () => {
        const bookmark = await mount();

        expect(glyph(bookmark)).toBeNull();
        expect(bookmark.getAttribute("state")).toBe("hidden");
    });

    it.each([
        ["unmarked", "M336"],
        ["marked", "M0 512"],
    ] as const)("renders the %s glyph", async (state, pathStart) => {
        const bookmark = await mount({ state });

        expect(glyph(bookmark)).not.toBeNull();
        expect(bookmark.getAttribute("state")).toBe(state);

        expect(glyph(bookmark)!.querySelector("path")!.getAttribute("d")).toMatch(
            new RegExp(`^${pathStart}`),
        );
    });

    it("hides the glyph again when the state returns to hidden", async () => {
        const bookmark = await mount({ state: "marked" });
        bookmark.state = "hidden";
        await bookmark.updateComplete;

        expect(glyph(bookmark)).toBeNull();
    });
});
