import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("Report invalid CSS", () => {
    const { diagnostics } = getDiagnostics("css`\n:host { color: ; }\n`", {
        rules: { "no-invalid-css": true },
    });
    hasDiagnostic(diagnostics, "no-invalid-css");
});

test("Don't report vendor-prefixed properties without a standard counterpart", () => {
    const { diagnostics } = getDiagnostics("css`\n:host { -webkit-user-select: none; }\n`", {
        rules: { "no-invalid-css": true },
    });
    hasNoDiagnostics(diagnostics);
});
