import "#elements/ak-expansion-toggle";
import { akExpansionToggle, type ExpansionToggle } from "#elements/ak-expansion-toggle";

import { afterEach, describe, expect, it, vi } from "vitest";

import { html, render, TemplateResult } from "lit";

async function mount(template: TemplateResult): Promise<ExpansionToggle> {
    const host = document.createElement("div");
    document.body.append(host);
    render(template, host);

    const toggle = host.querySelector("ak-expansion-toggle")!;
    // Let `slotchange` land, then wait for the re-render it causes.
    await new Promise((resolve) => setTimeout(resolve));
    await toggle.updateComplete;

    return toggle;
}

const button = (toggle: ExpansionToggle) => toggle.shadowRoot!.querySelector("button")!;

const part = (toggle: ExpansionToggle, name: string) =>
    toggle.shadowRoot!.querySelector<HTMLElement>(`[part="${name}"]`)!;

async function click(toggle: ExpansionToggle) {
    button(toggle).click();
    await toggle.updateComplete;
}

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-expansion-toggle state", () => {
    it("starts collapsed", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);

        expect(toggle.expanded).toBe(false);
        expect(toggle.hasAttribute("expanded")).toBe(false);
        expect(button(toggle).getAttribute("aria-expanded")).toBe("false");
    });

    it("toggles and reflects `expanded` on click", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);

        await click(toggle);
        expect(toggle.expanded).toBe(true);
        expect(toggle.hasAttribute("expanded")).toBe(true);
        expect(button(toggle).getAttribute("aria-expanded")).toBe("true");

        await click(toggle);
        expect(toggle.expanded).toBe(false);
        expect(toggle.hasAttribute("expanded")).toBe(false);
    });

    it("dispatches a composed, bubbling ToggleEvent with the old and new states", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);
        const listener = vi.fn<(ev: ToggleEvent) => void>();
        document.body.addEventListener("toggle", listener as unknown as EventListener);

        await click(toggle);
        await click(toggle);
        document.body.removeEventListener("toggle", listener as unknown as EventListener);

        const states = listener.mock.calls.map(([ev]) => [ev.oldState, ev.newState]);

        expect(states).toEqual([
            ["closed", "open"],
            ["open", "closed"],
        ]);

        expect(listener.mock.calls[0][0]).toBeInstanceOf(ToggleEvent);
        expect(listener.mock.calls[0][0].composed).toBe(true);
    });
});

describe("ak-expansion-toggle labelling", () => {
    it("names an icon-only toggle by its state", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);

        expect(button(toggle).getAttribute("aria-label")).toBe("Open");
        expect(button(toggle).hasAttribute("aria-labelledby")).toBe(false);
        expect(part(toggle, "label").hidden).toBe(true);

        await click(toggle);
        expect(button(toggle).getAttribute("aria-label")).toBe("Close");
    });

    it("uses open-label and close-label when provided", async () => {
        const toggle = await mount(
            html`<ak-expansion-toggle
                open-label="Reveal"
                close-label="Conceal"
            ></ak-expansion-toggle>`,
        );

        expect(button(toggle).getAttribute("aria-label")).toBe("Reveal");
        await click(toggle);
        expect(button(toggle).getAttribute("aria-label")).toBe("Conceal");
    });

    it("is labelled by slotted label content instead of aria-label", async () => {
        const toggle = await mount(akExpansionToggle({ content: "Advanced settings" }));
        const labelId = part(toggle, "label").id;

        expect(part(toggle, "label").hidden).toBe(false);
        expect(button(toggle).getAttribute("aria-labelledby")).toBe(labelId);
        expect(button(toggle).hasAttribute("aria-label")).toBe(false);
    });

    it("toggles when the label is clicked", async () => {
        const toggle = await mount(akExpansionToggle({ content: "Advanced settings" }));
        toggle.querySelector<HTMLElement>('[slot="label"]')!.click();
        await toggle.updateComplete;

        expect(toggle.expanded).toBe(true);
    });
});

describe("ak-expansion-toggle reversed", () => {
    it("does not add the attribute by default", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);

        expect(toggle.hasAttribute("reversed")).toBe(false);

        expect(getComputedStyle(part(toggle, "expansion-toggle")).flexDirection).not.toBe(
            "row-reverse",
        );
    });

    it("reflects the property and reverses the layout", async () => {
        const toggle = await mount(html`<ak-expansion-toggle></ak-expansion-toggle>`);
        toggle.reversed = true;
        await toggle.updateComplete;

        expect(toggle.hasAttribute("reversed")).toBe(true);

        expect(getComputedStyle(part(toggle, "expansion-toggle")).flexDirection).toBe(
            "row-reverse",
        );
    });
});
