import { AKLabel } from "#components/ak-label";

import { expect, it } from "vitest";

import { html, render } from "lit";

it("leaves required semantics on the input and keeps the label marker", () => {
    const container = document.createElement("div");

    render(
        html`${AKLabel({ required: true, htmlFor: "field" }, "Name")}
            <input id="field" required />`,
        container,
    );

    const label = container.querySelector("label")!;
    expect(label.hasAttribute("aria-required")).toBe(false);
    expect(label.querySelector("[data-required-label]")).not.toBeNull();
    expect(container.querySelector("input")!.required).toBe(true);
});
