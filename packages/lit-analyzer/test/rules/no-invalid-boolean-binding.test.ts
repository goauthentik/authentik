import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

// Skipped upstream too: the rule id exists but no rule module implements it.
test.skip("Emits 'no-invalid-boolean-binding' diagnostic when a boolean binding is used on a non-boolean type", () => {
    const { diagnostics } = getDiagnostics('html`<input ?type="${true}" />`');
    hasDiagnostic(diagnostics, "no-invalid-boolean-binding");
});

test.skip("Emits no 'no-invalid-boolean-binding' diagnostic when the rule is turned off", () => {
    const { diagnostics } = getDiagnostics('html`<input ?type="${true}" />`', {
        rules: { "no-invalid-boolean-binding": "off" },
    });
    hasNoDiagnostics(diagnostics);
});

test.skip("Emits no 'no-invalid-boolean-binding' diagnostic when a boolean binding is used on a boolean type", () => {
    const { diagnostics } = getDiagnostics('html`<input ?disabled="${true}" />`');
    hasNoDiagnostics(diagnostics);
});
