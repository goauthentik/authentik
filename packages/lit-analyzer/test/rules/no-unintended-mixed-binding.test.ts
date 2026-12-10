import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test('Report mixed binding with expression and "', () => {
    const { diagnostics } = getDiagnostics('html`<input value=${"foo"}" />`');
    hasDiagnostic(diagnostics, "no-unintended-mixed-binding");
});

test("Report mixed binding with expression and '", () => {
    const { diagnostics } = getDiagnostics("html`<input value=${'foo'}' />`");
    hasDiagnostic(diagnostics, "no-unintended-mixed-binding");
});

test("Report mixed binding with expression and }", () => {
    const { diagnostics } = getDiagnostics("html`<input value=${'foo'}} />`");
    hasDiagnostic(diagnostics, "no-unintended-mixed-binding");
});

test("Report mixed binding with expression and /", () => {
    const { diagnostics } = getDiagnostics("html`<input value=${'foo'}/>`");
    hasDiagnostic(diagnostics, "no-unintended-mixed-binding");
});

test("Don't report mixed binding with expression and %", () => {
    const { diagnostics } = getDiagnostics("html`<input value=${42}% />`");
    hasNoDiagnostics(diagnostics);
});

test("Don't report mixed event listener binding directly followed by /", () => {
    const { diagnostics } = getDiagnostics("html`<input @input=${console.log}/>`");
    hasNoDiagnostics(diagnostics);
});

test("Report mixed binding with expression and } inside quotes", () => {
    const { diagnostics } = getDiagnostics('html`<input value="${"foo"}}" />`');
    hasDiagnostic(diagnostics, "no-unintended-mixed-binding");
});
