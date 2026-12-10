import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("'no-missing-element-type-definition' reports diagnostic when element is not in HTMLElementTagNameMap", () => {
    const { diagnostics } = getDiagnostics(
        `
		class MyElement extends HTMLElement { }; 
		customElements.define("my-element", MyElement)
	`,
        {
            rules: { "no-missing-element-type-definition": true },
        },
    );

    hasDiagnostic(diagnostics, "no-missing-element-type-definition");
});

test("'no-missing-element-type-definition' reports no diagnostic when element is not in HTMLElementTagNameMap", () => {
    const { diagnostics } = getDiagnostics(
        `
		class MyElement extends HTMLElement { }; 
		customElements.define("my-element", MyElement)
		declare global {
			interface HTMLElementTagNameMap {
				"my-element": MyElement
			}
		}
	`,
        {
            rules: { "no-missing-element-type-definition": true },
        },
    );

    hasNoDiagnostics(diagnostics);
});
