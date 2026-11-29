import "#elements/ak-drawer/ak-drawer";
import type { AkDrawer } from "#elements/ak-drawer/ak-drawer";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

let drawer: AkDrawer;
let pageStyle: HTMLStyleElement;

const part = (name: string) =>
    drawer.shadowRoot!.querySelector<HTMLElement>(`.ak-v2-c-drawer__${name}`)!;

beforeEach(async () => {
    // Like PatternFly's base styles on the flow page
    pageStyle = document.createElement("style");
    pageStyle.textContent = "html, body { height: 100%; margin: 0; }";
    document.head.append(pageStyle);

    drawer = document.createElement("ak-drawer");
    drawer.innerHTML = `<div style="height: 3000px"></div><div slot="panel"></div>`;
    document.body.append(drawer);
    await drawer.updateComplete;
});

afterEach(() => {
    window.scrollTo(0, 0);
    drawer.remove();
    pageStyle.remove();
});

describe("ak-drawer", () => {
    it("scrolls the document in overlay mode", () => {
        window.scrollTo(0, 500);

        expect(window.scrollY).toBe(500);
    });

    it("keeps the overlay panel in view while the page scrolls", async () => {
        drawer.expanded = true;
        await drawer.updateComplete;
        window.scrollTo(0, 500);

        expect(part("panel").getBoundingClientRect().top).toBe(0);
    });
});
