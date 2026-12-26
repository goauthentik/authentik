import "#elements/locale/ak-locale-select";

import type { AKLocaleSelect } from "#elements/locale/ak-locale-select";

import { afterEach, expect, it } from "vitest";

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();
});

it("sets the accessible name on the select element instead of the label", async () => {
    const el = document.createElement("ak-locale-select") as AKLocaleSelect;
    el.can = () => false;
    containers.push(el);
    document.body.append(el);
    await el.updateComplete;

    const label = el.shadowRoot!.querySelector("label")!;
    const select = el.shadowRoot!.querySelector("select")!;

    expect(label.hasAttribute("aria-label")).toBe(false);
    expect(select.getAttribute("aria-label")).toBe("Select language");
});
