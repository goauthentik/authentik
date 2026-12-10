import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";

import { expect, test } from "vitest";

test("Cannot assign 'undefined' in attribute binding", () => {
    const { diagnostics } = getDiagnostics(
        'html`<input maxlength="${{} as number | undefined}" />`',
    );
    hasDiagnostic(diagnostics, "no-nullable-attribute-binding");
});

test("Can assign 'undefined' in property binding", () => {
    const { diagnostics } = getDiagnostics([
        makeElement({ slots: ["foo: number | undefined"] }),
        'html`<my-element .foo="${{} as number | undefined}" />`',
    ]);
    hasNoDiagnostics(diagnostics);
});

test("Cannot assign 'null' in attribute binding", () => {
    const { diagnostics } = getDiagnostics('html`<input maxlength="${{} as number | null}" />`');
    hasDiagnostic(diagnostics, "no-nullable-attribute-binding");
});

test("Can assign 'null' in property binding", () => {
    const { diagnostics } = getDiagnostics(
        'html`<input .selectionEnd="${{} as number | null}" />`',
    );
    hasNoDiagnostics(diagnostics);
});

test("Message for 'null' in attribute detects null type correctly", () => {
    const { diagnostics } = getDiagnostics('html`<input maxlength="${{} as number | null}" />`');
    hasDiagnostic(diagnostics, "no-nullable-attribute-binding");

    expect(diagnostics[0]!.message.includes("can end up binding the string 'null'")).toBe(true);
});

test("Message for 'undefined' in attribute detects undefined type correctly", () => {
    const { diagnostics } = getDiagnostics(
        'html`<input maxlength="${{} as number | undefined}" />`',
    );
    hasDiagnostic(diagnostics, "no-nullable-attribute-binding");

    expect(diagnostics[0]!.message.includes("can end up binding the string 'undefined'")).toBe(
        true,
    );
});
