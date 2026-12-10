import { analyzeText } from "#index";
import { assertHasMembers, getComponentProp } from "#test/helpers/util";

import { expect, test } from "vitest";

const membersOf = (analysis: ReturnType<typeof analyzeText>) =>
    analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

const unset = {
    visibility: undefined,
    reflect: undefined,
    deprecated: undefined,
    required: undefined,
};

test("jsdoc: Discovers properties with @prop", () => {
    using analysis = analyzeText(`
    /**
     * @element
     * @prop {String} [prop1=def] - This is a comment
     * @attr {MySuperType} attr1
     * @prop {number} size
     * @attr [size=123]
     * @prop {MyType} this is a prop with no name
     */
    class MyElement extends HTMLElement {}
    `);

    assertHasMembers(
        membersOf(analysis),
        [
            {
                ...unset,
                kind: "property",
                propName: "prop1",
                attrName: undefined,
                jsDoc: { description: "This is a comment" },
                default: "def",
                typeHint: "String",
                type: () => ({ kind: "any" }),
            },
            {
                ...unset,
                kind: "attribute",
                propName: undefined,
                attrName: "attr1",
                jsDoc: undefined,
                default: undefined,
                typeHint: "MySuperType",
                type: () => ({ kind: "string" }),
            },
            {
                ...unset,
                kind: "property",
                propName: "size",
                attrName: "size",
                jsDoc: undefined,
                default: 123,
                typeHint: "number",
                type: () => ({ kind: "number" }),
            },
        ],
        analysis.checker,
    );
});

test("jsdoc: Discovers attributes defined on getters with @attr", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        /**
         * This is a comment
         * @attr {boolean} [auto-reload=false]
         */
        get autoReload() {
            return this.hasAttribute('auto-reload');
        }
    }
    `);

    assertHasMembers(
        membersOf(analysis),
        [
            {
                ...unset,
                kind: "property",
                propName: "autoReload",
                attrName: "auto-reload",
                jsDoc: { description: "This is a comment" },
                default: false,
                typeHint: "boolean",
                type: () => ({ kind: "boolean" }),
                visibility: "public",
            },
        ],
        analysis.checker,
    );
});

test("jsDoc: Handles @readonly on members", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        /**
         * @readonly
         */
        myProp = "foo";
    }
    `);
    const members = membersOf(analysis);

    assertHasMembers(
        members,
        [{ kind: "property", propName: "myProp", type: () => ({ kind: "string" }) }],
        analysis.checker,
    );
    expect(members[0]!.modifiers).toEqual(new Set(["readonly"]));
});

test("jsDoc: Handles @ignore jsdoc tag", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        /**
         * @ignore
         */
        myMethod () {
            /**
             * @ignore
             */
            this.dispatchEvent(new CustomEvent("my-event"));
        }

        /**
         * @ignore
         */
        foo = "bar";
    }
    `);
    const { events, methods, members } = analysis.results[0]!.componentDefinitions[0]!.declaration!;

    expect(events).toHaveLength(0);
    expect(members).toHaveLength(0);
    expect(methods).toHaveLength(0);
});

test("jsDoc: Handles visibility modifier on internal event", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        myMethod () {
            /**
             * @private
             */
            this.dispatchEvent(new CustomEvent("my-event"));
        }
    }
    `);
    const [event] = analysis.results[0]!.componentDefinitions[0]!.declaration!.events;

    expect(event?.visibility).toBe("private");
});

test("jsDoc: Handles visibility modifier on constructor assignment", () => {
    using analysis = analyzeText({
        fileName: "test.js",
        text: `
        /**
         * @element
         */
        class MyElement extends HTMLElement {
            constructor () {
                super();
                /**
                 * @protected
                 */
                this.foo = "bar";
            }
        }
        `,
    });

    expect(getComponentProp(membersOf(analysis), "foo")?.visibility).toBe("protected");
});
