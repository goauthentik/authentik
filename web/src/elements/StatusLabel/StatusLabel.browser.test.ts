import "#elements/ak-status-label";
import { afterEach, describe, expect, it, vi } from "vitest";

import { html, render } from "lit";

type StatusLabel = HTMLElementTagNameMap["ak-status-label"];

async function mount(template: unknown, style = ""): Promise<StatusLabel> {
    const host = document.createElement("div");
    host.setAttribute("style", style);
    document.body.append(host);
    render(template, host);

    const label = host.querySelector("ak-status-label")!;
    await label.updateComplete;

    return label;
}

const text = (label: StatusLabel) => label.shadowRoot!.textContent!.replace(/\s+/g, " ").trim();

const icon = (label: StatusLabel) => label.shadowRoot!.querySelector("i");

const iconClasses = (label: StatusLabel) => [...(icon(label)?.classList ?? [])].sort();

afterEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
});

describe("ak-status-label state", () => {
    it("renders a good state as a green check reading Yes", async () => {
        const label = await mount(html`<ak-status-label good></ak-status-label>`);

        expect(text(label)).toBe("Yes");
        expect(label.getAttribute("color")).toBe("green");
        expect(iconClasses(label)).toEqual(["fa-check", "fa-fw", "fas"]);
    });

    it("renders the default bad state as a red cross reading No", async () => {
        const label = await mount(html`<ak-status-label></ak-status-label>`);

        expect(text(label)).toBe("No");
        expect(label.getAttribute("color")).toBe("red");
        expect(iconClasses(label)).toEqual(["fa-fw", "fa-times", "fas"]);
    });

    it.each([
        ["error", "red", "fa-times"],
        ["warning", "orange", "fa-exclamation-triangle"],
        ["danger", "red", "fa-exclamation-triangle"],
        ["info", "gray", "fa-info-circle"],
        ["neutral", "gray", "fa-times"],
    ])("renders a bad %s state as %s with %s", async (type, color, glyph) => {
        const label = await mount(html`<ak-status-label type=${type}></ak-status-label>`);

        expect(label.getAttribute("color")).toBe(color);
        expect(iconClasses(label)).toEqual(["fa-fw", "fas", glyph].sort());
    });

    it("ignores the type when good", async () => {
        const label = await mount(html`<ak-status-label good type="warning"></ak-status-label>`);

        expect(label.getAttribute("color")).toBe("green");
        expect(iconClasses(label)).toEqual(["fa-check", "fa-fw", "fas"]);
    });

    it("follows a change to `good` after first render", async () => {
        const label = await mount(html`<ak-status-label></ak-status-label>`);
        label.good = true;
        await label.updateComplete;

        expect(text(label)).toBe("Yes");
        expect(label.getAttribute("color")).toBe("green");
    });
});

describe("ak-status-label text", () => {
    it("uses good-label when good", async () => {
        const label = await mount(
            html`<ak-status-label good good-label="Hurray" bad-label="Boo"></ak-status-label>`,
        );

        expect(text(label)).toBe("Hurray");
    });

    it("uses bad-label when not good", async () => {
        const label = await mount(
            html`<ak-status-label good-label="Hurray" bad-label="Boo"></ak-status-label>`,
        );

        expect(text(label)).toBe("Boo");
    });
});

describe("ak-status-label invalid type", () => {
    it.each(["bogus", "success"])(
        "warns on '%s' and renders the text without color or icon",
        async (type) => {
            const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
            const label = await mount(html`<ak-status-label type=${type}></ak-status-label>`);

            expect(warn).toHaveBeenCalledWith(expect.stringContaining(`'${type}'`));
            expect(text(label)).toBe("No");
            expect(label.hasAttribute("color")).toBe(false);
            expect(icon(label)).toBeNull();
        },
    );
});

describe("ak-status-label compact", () => {
    it("reflects the compact property to the attribute", async () => {
        const label = await mount(html`<ak-status-label></ak-status-label>`);
        label.compact = true;
        await label.updateComplete;

        expect(label.hasAttribute("compact")).toBe(true);
    });
});

describe("ak-status-label accessibility", () => {
    it("is not a live region", async () => {
        const label = await mount(html`<ak-status-label good></ak-status-label>`);

        expect(label.shadowRoot!.querySelector("[role], [aria-live], [aria-label]")).toBeNull();
    });

    it("hides the icon from assistive technology", async () => {
        const label = await mount(html`<ak-status-label good></ak-status-label>`);

        expect(icon(label)!.getAttribute("aria-hidden")).toBe("true");
    });
});

describe("ak-status-label gray", () => {
    it("keeps its own gray fill, which ak-label does not define", async () => {
        const label = await mount(
            html`<ak-status-label type="neutral"></ak-status-label>`,
            "--ak-c-label--m-gray--BackgroundColor: rgb(1, 2, 3)",
        );

        const fill = label.shadowRoot!.querySelector<HTMLElement>('[part="label"]')!;

        expect(getComputedStyle(fill).backgroundColor).toBe("rgb(1, 2, 3)");
    });
});
