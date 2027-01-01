import "#elements/ak-alert";
import { akAlert, type Alert, Level } from "#elements/ak-alert";

import { afterEach, describe, expect, it } from "vitest";

import { html, render, TemplateResult } from "lit";

async function mount(template: TemplateResult): Promise<Alert> {
    const host = document.createElement("div");
    document.body.append(host);
    render(template, host);

    const alert = host.querySelector("ak-alert")!;
    // Normalizing a legacy level name in willUpdate schedules one more update.
    await alert.updateComplete;
    await alert.updateComplete;

    return alert;
}

const part = (alert: Alert, name: string) =>
    alert.shadowRoot!.querySelector<HTMLElement>(`[part="${name}"]`)!;

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-alert", () => {
    it("defaults to the warning level and the exclamation icon", async () => {
        const alert = await mount(html`<ak-alert><p>Careful</p></ak-alert>`);

        expect(alert.getAttribute("level")).toBe("warning");

        expect(part(alert, "icon").querySelector("i")!.classList).toContain(
            "fa-exclamation-circle",
        );
    });

    it("slots its content into the title", async () => {
        const alert = await mount(akAlert({}, "Careful"));
        const slot = part(alert, "title").querySelector("slot")!;

        expect(slot.assignedElements()[0].textContent).toBe("Careful");
    });

    it.each(["pf-m-info", "pf-m-danger"])("normalizes the legacy level name %s", async (legacy) => {
        const alert = await mount(html`<ak-alert level=${legacy}></ak-alert>`);

        expect(alert.level).toBe(legacy.slice("pf-m-".length));
        expect(alert.getAttribute("level")).toBe(legacy.slice("pf-m-".length));
    });

    it("accepts the Level enum", async () => {
        const alert = await mount(akAlert({ level: Level.Success }));

        expect(alert.getAttribute("level")).toBe("success");
    });

    it("reflects inline and plain so the stylesheet can see them", async () => {
        const alert = await mount(html`<ak-alert></ak-alert>`);
        alert.inline = true;
        alert.plain = true;
        await alert.updateComplete;

        expect(alert.hasAttribute("inline")).toBe(true);
        expect(alert.hasAttribute("plain")).toBe(true);
    });

    it("omits boolean attributes when akAlert receives false", async () => {
        const alert = await mount(akAlert({ inline: false, plain: false }, "Default"));

        expect(alert.hasAttribute("inline")).toBe(false);
        expect(alert.hasAttribute("plain")).toBe(false);
        expect(alert.inline).toBeFalsy();
        expect(alert.plain).toBeFalsy();
    });

    it("keeps the container part that callers style through ::part()", async () => {
        const alert = await mount(html`<ak-alert></ak-alert>`);

        expect(part(alert, "container")).not.toBeNull();
    });
});
