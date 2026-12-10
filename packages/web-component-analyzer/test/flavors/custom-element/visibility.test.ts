import { analyzeText } from "#index";
import { assertHasMembers } from "#test/helpers/util";

import { expect, test } from "vitest";

test("Handles TypeScript visibility modifiers", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        private myProp1;
        protected myProp2;
    }
    `);
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(
        members,
        [
            { kind: "property", propName: "myProp1", visibility: "private" },
            { kind: "property", propName: "myProp2", visibility: "protected" },
        ],
        analysis.checker,
    );
});

test("Handles visibility for private '_' prefixed names", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        _myProp = 123;
        _myMethod () {}
    }
    `);
    const { members = [], methods = [] } =
        analysis.results[0]!.componentDefinitions[0]?.declaration ?? {};

    expect(methods[0]?.name).toBe("_myMethod");
    expect(methods[0]?.visibility).toBe("private");
    assertHasMembers(
        members,
        [{ kind: "property", propName: "_myProp", visibility: "private" }],
        analysis.checker,
    );
});
