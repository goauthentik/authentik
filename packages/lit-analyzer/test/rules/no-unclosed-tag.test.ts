import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("Report unclosed tags", () => {
    const { diagnostics } = getDiagnostics("html`<div><div></div>`", {
        rules: { "no-unclosed-tag": true },
    });
    hasDiagnostic(diagnostics, "no-unclosed-tag");
});

test("Don't report self closed tags", () => {
    const { diagnostics } = getDiagnostics("html`<img />`", { rules: { "no-unclosed-tag": true } });
    hasNoDiagnostics(diagnostics);
});
