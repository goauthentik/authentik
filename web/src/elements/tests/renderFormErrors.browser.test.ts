import { renderFormErrors } from "#elements/forms/renderFormErrors";

import { afterEach, describe, expect, it } from "vitest";

import { render } from "lit";

let container: HTMLDivElement;

function mount(template: unknown) {
    container = document.body.appendChild(document.createElement("div"));
    render(template, container);

    return [...container.querySelectorAll<HTMLParagraphElement>("p")];
}

const texts = (paragraphs: HTMLParagraphElement[]) => paragraphs.map((p) => p.textContent?.trim());

afterEach(() => container?.remove());

describe("renderFormErrors", () => {
    it("renders nothing for missing or empty errors", () => {
        expect(mount(renderFormErrors())).toHaveLength(0);
        expect(mount(renderFormErrors({ errors: null }))).toHaveLength(0);
        expect(mount(renderFormErrors({ errors: [] }))).toHaveLength(0);
    });

    it("renders a string error as an alert", () => {
        const [p] = mount(renderFormErrors({ errors: ["This field is required."] }));

        expect(p.getAttribute("role")).toBe("alert");
        expect(p.getAttribute("aria-label")).toBe("This field is required.");
        expect(p.classList.contains("pf-m-error")).toBe(true);
        expect(p.textContent?.trim()).toBe("This field is required.");
        expect(p.querySelector("i")?.getAttribute("aria-hidden")).toBe("true");
    });

    it("prefixes field error tuples with the field name", () => {
        const paragraphs = mount(
            renderFormErrors({
                errors: [
                    ["username", "Already taken."],
                    ["email", "Invalid."],
                ],
            }),
        );

        expect(texts(paragraphs)).toEqual(["username: Already taken.", "email: Invalid."]);
    });

    it("extracts details from mixed error sources", () => {
        const paragraphs = mount(
            renderFormErrors({
                errors: [
                    "Plain.",
                    new Error("From an Error."),
                    { string: "From an ErrorDetail.", code: "invalid" },
                    { detail: "From a detail key." },
                    { nonFieldErrors: ["First.", "Second."] },
                ],
            }),
        );

        expect(texts(paragraphs)).toEqual([
            "Plain.",
            "From an Error.",
            "From an ErrorDetail.",
            "From a detail key.",
            "First., Second.",
        ]);
    });

    it("renders one alert per error", () => {
        expect(mount(renderFormErrors({ errors: ["a", "b", "c"] }))).toHaveLength(3);
    });
});
