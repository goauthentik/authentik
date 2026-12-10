import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";

import { test } from "vitest";

test("'no-incompatible-property-type' is not emitted for string types without configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property() color: string;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasNoDiagnostics(diagnostics);
});

test("'no-incompatible-property-type' is not emitted for string types with String configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property({type: String}) color: string;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasNoDiagnostics(diagnostics);
});

test("'no-incompatible-property-type' is emitted for string types with non-String configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property({type: Number}) color: string;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasDiagnostic(diagnostics, "no-incompatible-property-type");
});

test("'no-incompatible-property-type' is emitted for non-string types with no configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property() color: number;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasDiagnostic(diagnostics, "no-incompatible-property-type");
});

test("'no-incompatible-property-type' is emitted for number types with non-Number configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property({type: String}) color: number;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasDiagnostic(diagnostics, "no-incompatible-property-type");
});

test("'no-incompatible-property-type' is not emitted for number types with Number configuration", () => {
    const { diagnostics } = getDiagnostics(
        `
  /**
   * @element
	 */
	class MyElement extends LitElement {
		@property({type: Number}) color: number;
	}
	`,
        { rules: { "no-incompatible-property-type": "on" } },
    );

    hasNoDiagnostics(diagnostics);
});
