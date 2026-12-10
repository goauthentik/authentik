import { getDiagnostics, hasDiagnostic, hasNoDiagnostics } from "#test/helpers/analyze";
import type { TestFile } from "#test/helpers/compile";

import { test } from "vitest";

function makeTestElement({
    properties,
}: {
    properties?: Array<{ visibility: string; name: string; internal: boolean }>;
}): TestFile {
    return {
        fileName: "my-element.ts",
        text: `
		class MyElement extends HTMElement {
			${(properties || [])
                .map(
                    ({ name, visibility, internal }) =>
                        `@${internal ? "internalProperty" : "property"}() ${visibility} ${name}: any;`,
                )
                .join("\n")}
		};
		customElements.define("my-element", MyElement);
		`,
    };
}

test("Report public @internalProperty properties", () => {
    const { diagnostics } = getDiagnostics(
        makeTestElement({
            properties: [{ name: "foo", visibility: "public", internal: true }],
        }),
        {
            rules: { "no-property-visibility-mismatch": true },
        },
    );
    hasDiagnostic(diagnostics, "no-property-visibility-mismatch");
});

test("Report private @property properties", () => {
    const { diagnostics } = getDiagnostics(
        makeTestElement({
            properties: [{ name: "foo", visibility: "private", internal: false }],
        }),
        {
            rules: { "no-property-visibility-mismatch": true },
        },
    );
    hasDiagnostic(diagnostics, "no-property-visibility-mismatch");
});

test("Don't report regular public properties", () => {
    const { diagnostics } = getDiagnostics(
        makeTestElement({
            properties: [{ name: "foo", visibility: "public", internal: false }],
        }),
        {
            rules: { "no-property-visibility-mismatch": true },
        },
    );
    hasNoDiagnostics(diagnostics);
});
