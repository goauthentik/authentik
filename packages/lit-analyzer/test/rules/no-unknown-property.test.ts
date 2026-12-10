import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";

import { test } from "vitest";

test("Don't report unknown properties when 'no-unknown-property' is turned off", () => {
    const { diagnostics } = getDiagnostics("html`<input .foo='${''}' />`", {
        rules: { "no-unknown-property": false },
    });
    hasNoDiagnostics(diagnostics);
});

test("Report unknown properties on known element", () => {
    const { diagnostics } = getDiagnostics("html`<input .foo='${''}' />`", {
        rules: { "no-unknown-property": true },
    });
    hasDiagnostic(diagnostics, "no-unknown-property");
});

test("Don't report known properties", () => {
    const { diagnostics } = getDiagnostics(
        [
            makeElement({ properties: ["foo: string"] }),
            "html`<my-element .foo='${''}'></my-element>`",
        ],
        {
            rules: { "no-unknown-property": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});

test("Don't report unknown properties on unknown element", () => {
    const { diagnostics } = getDiagnostics(
        "html`<unknown-element .foo='${''}'></unknown-element>`",
        {
            rules: { "no-unknown-property": true, "no-unknown-tag-name": false },
        },
    );
    hasNoDiagnostics(diagnostics);
});

test("Don't report public methods bound as properties", () => {
    const { diagnostics } = getDiagnostics(
        [
            {
                fileName: "my-element.ts",
                text: `
                class MyElement extends HTMLElement {
                    getValue(): Promise<number> { return Promise.resolve(1); }
                    protected secret(): void {}
                }
                customElements.define("my-element", MyElement);
                `,
            },
            "html`<my-element .getValue=${() => Promise.resolve(2)}></my-element>`",
        ],
        { rules: { "no-unknown-property": true } },
    );
    hasNoDiagnostics(diagnostics);
});

test("Report protected methods bound as properties", () => {
    const { diagnostics } = getDiagnostics(
        [
            {
                fileName: "my-element.ts",
                text: `
                class MyElement extends HTMLElement {
                    protected secret(): void {}
                }
                customElements.define("my-element", MyElement);
                `,
            },
            "html`<my-element .secret=${() => {}}></my-element>`",
        ],
        { rules: { "no-unknown-property": true } },
    );
    hasDiagnostic(diagnostics, "no-unknown-property");
});
