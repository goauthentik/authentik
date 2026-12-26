import { AKLabel } from "#components/ak-label";

import { afterEach, expect, it } from "vitest";

import { render } from "lit";

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();
});

it("does not set aria-required on the label element", () => {
    const container = document.createElement("div");
    containers.push(container);
    document.body.append(container);

    render(AKLabel({ htmlFor: "field-email", required: true }, "Email"), container);

    const label = container.querySelector("label")!;
    expect(label.hasAttribute("aria-required")).toBe(false);

    expect(label.querySelector(".pf-c-form__label-text")?.getAttribute("data-required-label")).toBe(
        "Required",
    );
});
