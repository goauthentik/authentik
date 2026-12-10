import { analyzeText, parseJsDocTypeExpression } from "#index";

import { expect, test } from "vitest";

test("Parse required and union", () => {
    using analysis = analyzeText("export {};");

    expect(parseJsDocTypeExpression("!Array|undefined", analysis)).toEqual({
        kind: "union",
        types: [{ kind: "array", element: { kind: "any" } }, { kind: "undefined" }],
    });
});
