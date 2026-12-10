import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";
import type { TestFile } from "#test/helpers/compile";

import { expect, test } from "vitest";

test("Report missing imports of custom elements", () => {
    const { diagnostics } = getDiagnostics([makeElement({}), "html`<my-element></my-element>`"], {
        rules: { "no-missing-import": true },
    });
    hasDiagnostic(diagnostics, "no-missing-import");
});

test("Don't report missing imports when the custom element has been imported 1", () => {
    const { diagnostics } = getDiagnostics(
        [makeElement({}), "import './my-element'; html`<my-element></my-element>`"],
        {
            rules: { "no-missing-import": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});

test("Don't report missing imports when the custom element has been imported 2", () => {
    const { diagnostics } = getDiagnostics(
        [
            makeElement({}),
            {
                fileName: "file2.ts",
                text: "import './my-element'",
            },
            "import './file2'; html`<my-element></my-element>`",
        ],
        { rules: { "no-missing-import": true } },
    );
    hasNoDiagnostics(diagnostics);
});

/**
 * The old tests rendered the code fix text; fixes are not rendered yet, so
 * these assert the import path carried on the diagnostic's fix data.
 */
function importPathOfFix(files: Parameters<typeof getDiagnostics>[0]): string | undefined {
    const { diagnostics } = getDiagnostics(files, { rules: { "no-missing-import": true } });
    const fix = diagnostics[0]?.fix?.();
    const [first] = Array.isArray(fix) ? fix : fix ? [fix] : [];
    const action = first?.actions.find((candidate) => candidate.kind === "import");

    return action?.kind === "import" ? action.path : undefined;
}

test("Suggest adding correct import statement", () => {
    expect(importPathOfFix([makeElement({}), "html`<my-element></my-element>`"])).toBe(
        "./my-element",
    );
});

test("Suggest adding correct import statement for element in nested folder", () => {
    const nestedElement: TestFile = {
        fileName: "1/2/3/4/5/my-element.ts",
        text: `
        class MyElement extends HTMLElement {
        };
        customElements.define("my-element", MyElement);
        `,
    };

    expect(importPathOfFix([nestedElement, "html`<my-element></my-element>`"])).toBe(
        "./1/2/3/4/5/my-element",
    );
});

test("Don't report a tag rendered by a module its defining file imports", () => {
    const { diagnostics } = getDiagnostics(
        [
            {
                fileName: "my-element.ts",
                text: `
                import { MyElement } from "./impl";
                customElements.define("my-element", MyElement);
                `,
            },
            {
                fileName: "impl.ts",
                entry: true,
                text: "export class MyElement extends HTMLElement {}; export const render = () => html`<my-element></my-element>`;",
            },
        ],
        { rules: { "no-missing-import": true } },
    );
    hasNoDiagnostics(diagnostics);
});
