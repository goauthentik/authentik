import { analyzeText } from "#index";
import { assertHasMembers } from "#test/helpers/util";

import { expect, test } from "vitest";

test("Readonly modifier is found", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        readonly myProp!: string;
    }
    `);
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(members, [{ kind: "property", propName: "myProp" }], analysis.checker);
    expect(members[0]!.modifiers).toEqual(new Set(["readonly"]));
});

test("Getters have the readonly modifier", () => {
    using analysis = analyzeText({
        fileName: "test.js",
        text: `
        /**
         * @element
         */
        class MyElement extends HTMLElement {
            get myProp() {
                return "foo";
            }
        }
        `,
    });
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(
        members,
        [{ kind: "property", propName: "myProp", type: () => ({ kind: "string" }) }],
        analysis.checker,
    );
    expect(members[0]!.modifiers).toEqual(new Set(["readonly"]));
});

test("Getter and setter become one property without readonly modifier", () => {
    using analysis = analyzeText({
        fileName: "test.js",
        text: `
        /**
         * @element
         */
        class MyElement extends HTMLElement {
            get myProp() {
                return "foo";
            }
            set myProp(value) {}
        }
        `,
    });
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(
        members,
        [{ kind: "property", propName: "myProp", type: () => ({ kind: "string" }) }],
        analysis.checker,
    );
    expect(members[0]!.modifiers).toBeUndefined();
});
