import {
    getDiagnostics,
    hasDiagnostic,
    hasNoDiagnostics,
    makeElement,
} from "#test/helpers/analyze";

import { test } from "vitest";

test("Complex types are not assignable using an attribute binding", () => {
    const { diagnostics } = getDiagnostics('html`<input placeholder="${{foo: "bar"}}" />`');
    hasDiagnostic(diagnostics, "no-complex-attribute-binding");
});

test("Complex types are assignable using a property binding", () => {
    const { diagnostics } = getDiagnostics('html`<input .onclick="${() => {}}" />`');
    hasNoDiagnostics(diagnostics);
});

test("Primitives are not assignable to complex type using an attribute binding", () => {
    const { diagnostics } = getDiagnostics([
        makeElement({ properties: ["complex = {foo: string}"] }),
        'html`<my-element complex="bar"></my-element>`',
    ]);
    hasDiagnostic(diagnostics, "no-complex-attribute-binding");
});

test("Complex types are assignable using property binding", () => {
    const { diagnostics } = getDiagnostics([
        makeElement({ properties: ["complex = {foo: string}"] }),
        'html`<my-element .complex="${{foo: "bar"}}"></my-element>`',
    ]);
    hasNoDiagnostics(diagnostics);
});

test("Don't check for the assignability of complex types in attribute bindings if the type is a custom lit directive", () => {
    const { diagnostics } = getDiagnostics(
        'type Part = {}; type ifExists = (val: any) => (part: Part) => void; html`<input maxlength="${ifExists(123)}" />`',
    );
    hasNoDiagnostics(diagnostics);
});

test("Ignore element expressions", () => {
    const { diagnostics } = getDiagnostics("html`<input ${{x: 1}} />`", {
        rules: { "no-incompatible-type-binding": false },
    });
    hasNoDiagnostics(diagnostics);
});
