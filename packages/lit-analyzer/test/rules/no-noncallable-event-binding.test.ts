import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("Event binding: Callable value is bindable", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="${() => {}}" />`');
    hasNoDiagnostics(diagnostics);
});

test("Event binding: Non callback value is not bindable", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="${(():void => {})()}" />`');
    hasDiagnostic(diagnostics, "no-noncallable-event-binding");
});

test("Event binding: Number is not bindable", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="${123}" />`');
    hasDiagnostic(diagnostics, "no-noncallable-event-binding");
});

test("Event binding: Function is bindable", () => {
    const { diagnostics } = getDiagnostics('function foo() {}; html`<input @change="${foo}" />`');
    hasNoDiagnostics(diagnostics);
});

test("Event binding: Called function is not bindable", () => {
    const { diagnostics } = getDiagnostics('function foo() {}; html`<input @change="${foo()}" />`');
    hasDiagnostic(diagnostics, "no-noncallable-event-binding");
});

test("Event binding: Any type is bindable", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="${{} as any}" />`');
    hasNoDiagnostics(diagnostics);
});

test("Event binding: Object with callable 'handleEvent' is bindable 1", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="${{handleEvent: () => {}}}" />`');
    hasNoDiagnostics(diagnostics);
});

test("Event binding: Object with callable 'handleEvent' is bindable 2", () => {
    const { diagnostics } = getDiagnostics(
        'function foo() {}; html`<input @change="${{handleEvent: foo}}" />`',
    );
    hasNoDiagnostics(diagnostics);
});

test("Event binding: Object with called 'handleEvent' is not bindable", () => {
    const { diagnostics } = getDiagnostics(
        'function foo() {}; html`<input @change="${{handleEvent: foo()}}" />`',
    );
    hasDiagnostic(diagnostics, "no-noncallable-event-binding");
});

test("Event binding: Object literal without 'handleEvent' is not bindable", () => {
    const { diagnostics } = getDiagnostics(
        'function foo() {}; html`<input @change="${{foo: "bar"}}" />`',
    );
    hasDiagnostic(diagnostics, "no-noncallable-event-binding");
});

test("Event binding: Mixed value binding with first expression being callable is bindable", () => {
    const { diagnostics } = getDiagnostics('html`<input @change="foo${console.log}bar" />`');
    hasNoDiagnostics(diagnostics);
});
