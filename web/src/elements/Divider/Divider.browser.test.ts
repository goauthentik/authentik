import "#elements/ak-divider";
import { akDivider, type Divider } from "#elements/ak-divider";

import { afterEach, describe, expect, it } from "vitest";

import { html, render, TemplateResult } from "lit";

async function mount(template: TemplateResult): Promise<Divider> {
    const host = document.createElement("div");
    document.body.append(host);
    render(template, host);

    const divider = host.querySelector("ak-divider")!;
    await settle(divider);

    return divider;
}

// `slotchange` fires after the first render; let it land, then wait for the re-render it causes.
async function settle(divider: Divider) {
    await new Promise((resolve) => setTimeout(resolve));
    await divider.updateComplete;
}

const content = (divider: Divider) =>
    divider.shadowRoot!.querySelector<HTMLElement>('[part="content"]')!;

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-divider role", () => {
    it("is a separator when it has no content", async () => {
        const divider = await mount(html`<ak-divider></ak-divider>`);

        expect(divider.getAttribute("role")).toBe("separator");
        expect(content(divider).classList.contains("has-content")).toBe(false);
    });

    it("treats whitespace-only text as no content", async () => {
        const divider = await mount(html`<ak-divider> </ak-divider>`);

        expect(divider.getAttribute("role")).toBe("separator");
    });

    it.each([
        ["text", html`<ak-divider>or</ak-divider>`],
        ["an element", akDivider({ content: "or" })],
    ])("drops the separator role when slotted %s is present", async (_, template) => {
        const divider = await mount(template);

        expect(divider.hasAttribute("role")).toBe(false);
        expect(content(divider).classList.contains("has-content")).toBe(true);
    });

    it("restores the separator role when content is removed", async () => {
        const divider = await mount(html`<ak-divider><span>or</span></ak-divider>`);
        divider.replaceChildren();
        await settle(divider);

        expect(divider.getAttribute("role")).toBe("separator");
    });
});

describe("ak-divider attributes", () => {
    it("does not add variant or orientation attributes by default", async () => {
        const divider = await mount(html`<ak-divider></ak-divider>`);

        expect(divider.hasAttribute("variant")).toBe(false);
        expect(divider.hasAttribute("orientation")).toBe(false);
    });

    it("reflects variant and orientation properties to attributes", async () => {
        const divider = await mount(html`<ak-divider></ak-divider>`);
        divider.variant = "strong";
        divider.orientation = "vertical";
        await divider.updateComplete;

        expect(divider.getAttribute("variant")).toBe("strong");
        expect(divider.getAttribute("orientation")).toBe("vertical");
    });

    it.each([
        [undefined, "row"],
        ["horizontal", "row"],
        ["vertical", "column"],
    ] as const)("lays out orientation=%s as %s", async (orientation, direction) => {
        const divider = await mount(akDivider({ orientation }));
        const value = getComputedStyle(divider).getPropertyValue("--ak-c-divider--flex-direction");

        // The `row` default lives in Divider.root.css, which is not loaded here.
        expect(value.trim() || "row").toBe(direction);
    });
});
