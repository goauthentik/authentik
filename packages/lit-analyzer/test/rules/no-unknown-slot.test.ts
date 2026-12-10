import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";

import { test } from "vitest";

test("Report unknown slot name", () => {
    const { diagnostics } = getDiagnostics(
        [makeElement({ slots: ["foo"] }), "html`<my-element><div slot='bar'></div></my-element>`"],
        {
            rules: { "no-unknown-slot": true },
        },
    );
    hasDiagnostic(diagnostics, "no-unknown-slot");
});

test("Don't report known slot name", () => {
    const { diagnostics } = getDiagnostics(
        [makeElement({ slots: ["foo"] }), "html`<my-element><div slot='foo'></div></my-element>`"],
        {
            rules: { "no-unknown-slot": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});

test("Don't report known, unnamed slot name", () => {
    const { diagnostics } = getDiagnostics(
        [makeElement({ slots: [""] }), "html`<my-element><div slot=''></div></my-element>`"],
        {
            rules: { "no-unknown-slot": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});

test("Report missing slot attribute", () => {
    const { diagnostics } = getDiagnostics(
        [makeElement({ slots: ["foo"] }), "html`<my-element><div></div></my-element>`"],
        {
            rules: { "no-unknown-slot": true },
        },
    );
    hasDiagnostic(diagnostics, "no-unknown-slot");
});
