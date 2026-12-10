import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("Don't report legacy attributes when 'no-legacy-attribute' is turned off", () => {
    const { diagnostics } = getDiagnostics("html`<input required?=${true} />`", {
        rules: { "no-legacy-attribute": false },
    });
    hasNoDiagnostics(diagnostics);
});

test("Report legacy attributes on known element", () => {
    const { diagnostics } = getDiagnostics("html`<input required?=${true} />`", {
        rules: { "no-legacy-attribute": true },
    });
    hasDiagnostic(diagnostics, "no-legacy-attribute");
});

test("Report legacy attribute values on known element", () => {
    const { diagnostics } = getDiagnostics('html`<input value="{{foo}}" />`', {
        rules: { "no-legacy-attribute": true },
    });
    hasDiagnostic(diagnostics, "no-legacy-attribute");
});

test("Don't report non-legacy boolean attributes", () => {
    const { diagnostics } = getDiagnostics("html`<input ?required=${true} />`", {
        rules: { "no-legacy-attribute": true },
    });
    hasNoDiagnostics(diagnostics);
});

test("Don't report non-legacy attributes", () => {
    const { diagnostics } = getDiagnostics("html`<input required />`", {
        rules: { "no-legacy-attribute": true },
    });
    hasNoDiagnostics(diagnostics);
});
