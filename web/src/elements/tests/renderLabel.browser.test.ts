import { renderLabel } from "#elements/renderLabel";

import { afterEach, describe, expect, it } from "vitest";

import { html, render } from "lit";

let container: HTMLDivElement;

function mount(template: unknown) {
    container = document.body.appendChild(document.createElement("div"));
    render(template, container);

    return container.querySelector("label");
}

afterEach(() => container?.remove());

describe("renderLabel", () => {
    it("renders nothing without children", () => {
        expect(mount(renderLabel({ htmlFor: "x" }))).toBeNull();
        expect(mount(renderLabel({ htmlFor: "x" }, ""))).toBeNull();
    });

    it("renders an optional label", () => {
        const label = mount(renderLabel({ htmlFor: "username" }, "Username"))!;

        expect(label.htmlFor).toBe("username");
        expect(label.classList.contains("pf-c-form__label")).toBe(true);
        expect(label.getAttribute("aria-required")).toBe("false");

        const text = label.querySelector(".pf-c-form__label-text")!;
        expect(text.textContent).toBe("Username");
        expect(text.hasAttribute("data-required-label")).toBe(false);
    });

    it("marks a required label", () => {
        const label = mount(renderLabel({ htmlFor: "email", required: true }, "Email"))!;

        expect(label.getAttribute("aria-required")).toBe("true");

        expect(
            label.querySelector(".pf-c-form__label-text")!.getAttribute("data-required-label"),
        ).toBe("Required");
    });

    it("omits the for attribute when htmlFor is absent", () => {
        const label = mount(renderLabel({}, "Name"))!;

        expect(label.hasAttribute("for")).toBe(false);
    });

    it("appends className to the base class", () => {
        const label = mount(renderLabel({ className: "extra" }, "Name"))!;

        expect([...label.classList]).toEqual(["pf-c-form__label", "extra"]);
    });

    it("spreads remaining attributes onto the label", () => {
        const label = mount(renderLabel({ id: "label-id", title: "A title" }, "Name"))!;

        expect(label.id).toBe("label-id");
        expect(label.title).toBe("A title");
    });

    it("renders template children", () => {
        const label = mount(renderLabel({}, html`<strong>Bold</strong> name`))!;

        expect(label.querySelector(".pf-c-form__label-text strong")?.textContent).toBe("Bold");
    });
});
