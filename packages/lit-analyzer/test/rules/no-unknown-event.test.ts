import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("Don't report unknown events when 'no-unknown-event' is turned off", () => {
    const { diagnostics } = getDiagnostics("html`<input @foo='${console.log}' />`", {
        rules: { "no-unknown-event": false },
    });
    hasNoDiagnostics(diagnostics);
});

test("Report unknown events on known element", () => {
    const { diagnostics } = getDiagnostics("html`<input @foo='${console.log}' />`", {
        rules: { "no-unknown-event": true },
    });
    hasDiagnostic(diagnostics, "no-unknown-event");
});

test("Don't report known events", () => {
    const { diagnostics } = getDiagnostics("html`<input @click='${console.log}' />`", {
        rules: { "no-unknown-event": true },
    });
    hasNoDiagnostics(diagnostics);
});

test("Don't report unknown events on unknown element", () => {
    const { diagnostics } = getDiagnostics(
        "html`<unknown-element @foo='${console.log}'></unknown-element>`",
        {
            rules: { "no-unknown-event": true, "no-unknown-tag-name": false },
        },
    );
    hasNoDiagnostics(diagnostics);
});
