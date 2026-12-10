import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";

import { test } from "vitest";

test("Report unknown custom elements", () => {
    const { diagnostics } = getDiagnostics("html`<unknown-element></unknown-element>`", {
        rules: { "no-unknown-tag-name": true },
    });
    hasDiagnostic(diagnostics, "no-unknown-tag-name");
});

test("Don't report known built in elements", () => {
    const { diagnostics } = getDiagnostics("html`<div></div>`", {
        rules: { "no-unknown-tag-name": true },
    });
    hasNoDiagnostics(diagnostics);
});

test("Report unknown built in elements", () => {
    const { diagnostics } = getDiagnostics("html`<element></element>`", {
        rules: { "no-unknown-tag-name": true },
    });
    hasDiagnostic(diagnostics, "no-unknown-tag-name");
});

test("Don't report known custom elements found in other file", () => {
    const { diagnostics } = getDiagnostics([makeElement({}), "html`<my-element></my-element>`"], {
        rules: { "no-unknown-tag-name": true },
    });
    hasNoDiagnostics(diagnostics);
});

test("Don't report known custom element", () => {
    const { diagnostics } = getDiagnostics(
        "class MyElement extends HTMLElement {}; customElements.define('my-element', MyElement); html`<my-element></my-element>`",
        {
            rules: { "no-unknown-tag-name": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});
