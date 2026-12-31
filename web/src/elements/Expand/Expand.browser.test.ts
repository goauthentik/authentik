import "#elements/ak-expand";
import { akExpand, type Expand } from "#elements/ak-expand";

import { afterEach, describe, expect, it } from "vitest";

import { html, render, TemplateResult } from "lit";

async function mount(template: TemplateResult): Promise<Expand> {
    const host = document.createElement("div");
    document.body.append(host);
    render(template, host);

    const expand = host.querySelector("ak-expand")!;
    await expand.updateComplete;
    await expand.toggle.updateComplete;

    return expand;
}

const toggleText = (expand: Expand) =>
    expand.shadowRoot!.querySelector('[part="toggle-text"]')!.textContent?.trim();

async function click(expand: Expand) {
    expand.toggle.shadowRoot!.querySelector("button")!.click();
    await expand.updateComplete;
}

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-expand", () => {
    it("starts collapsed, with the content hidden", async () => {
        const expand = await mount(akExpand({}, "Secret"));

        expect(expand.expanded).toBe(false);
        expect(expand.content.hidden).toBe(true);
        expect(toggleText(expand)).toBe("Show more");
    });

    it("expands when the toggle is clicked, and collapses on a second click", async () => {
        const expand = await mount(akExpand({}, "Secret"));

        await click(expand);
        expect(expand.expanded).toBe(true);
        expect(expand.hasAttribute("expanded")).toBe(true);
        expect(expand.content.hidden).toBe(false);
        expect(toggleText(expand)).toBe("Show less");

        await click(expand);
        expect(expand.expanded).toBe(false);
        expect(expand.hasAttribute("expanded")).toBe(false);
        expect(expand.content.hidden).toBe(true);
    });

    it("starts expanded when the attribute is set", async () => {
        const expand = await mount(html`<ak-expand expanded>Secret</ak-expand>`);

        expect(expand.content.hidden).toBe(false);
        expect(expand.toggle.expanded).toBe(true);
    });

    it("uses text-open and text-closed for the toggle text", async () => {
        const expand = await mount(
            html`<ak-expand text-open="Hide key" text-closed="Reveal key">Secret</ak-expand>`,
        );

        expect(toggleText(expand)).toBe("Reveal key");
        await click(expand);
        expect(toggleText(expand)).toBe("Hide key");
    });

    it("points the toggle at the content it controls", async () => {
        const expand = await mount(akExpand({}, "Secret"));

        expect(expand.toggle.controls).toBe(expand.content);
    });

    it("renders slotted content in the content part", async () => {
        const expand = await mount(html`<ak-expand><p>Secret</p></ak-expand>`);
        const slot = expand.content.querySelector("slot")!;

        expect(slot.assignedElements().map((e) => e.textContent)).toEqual(["Secret"]);
    });
});
