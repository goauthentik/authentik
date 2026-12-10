import { analyzeText } from "#index";
import { assertHasMembers } from "#test/helpers/util";

import { test } from "vitest";

test("Property assignments in the constructor are picked up", () => {
    using analysis = analyzeText({
        fileName: "test.js",
        text: `
        class MyElement extends HTMLElement {
            constructor () {
                super();

                /**
                 * This is a property
                 */
                this.title = "My title";

                /**
                 * This property also has an attribute
                 * @attribute
                 */
                this.darkMode = false;

                this.item = { title: "foo", description: "bar" };

                this._formatter = null;
                this._timeout = setTimeout(console.log, 1000);
            }
        }

        customElements.define("my-element", MyElement);
        `,
    });
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];
    const base = {
        attrName: undefined,
        visibility: undefined,
        reflect: undefined,
        deprecated: undefined,
        required: undefined,
        typeHint: undefined,
    };

    assertHasMembers(
        members,
        [
            {
                ...base,
                kind: "property",
                propName: "title",
                jsDoc: { description: "This is a property" },
                default: "My title",
                type: () => ({ kind: "string" }),
            },
            {
                ...base,
                kind: "property",
                propName: "darkMode",
                attrName: "darkMode",
                jsDoc: { description: "This property also has an attribute" },
                default: false,
                type: () => ({ kind: "boolean" }),
            },
            {
                ...base,
                kind: "property",
                propName: "item",
                jsDoc: undefined,
                default: { title: "foo", description: "bar" },
                type: () => ({ kind: "object" }),
            },
            {
                ...base,
                kind: "property",
                propName: "_formatter",
                jsDoc: undefined,
                default: null,
                type: () => ({ kind: "any" }),
                visibility: "private",
            },
            {
                ...base,
                kind: "property",
                propName: "_timeout",
                jsDoc: undefined,
                default: undefined,
                type: () => ({ kind: "object" }),
                visibility: "private",
            },
        ],
        analysis.checker,
    );
});

test("Property assignments in the constructor are correctly merged", () => {
    using analysis = analyzeText({
        fileName: "test.js",
        text: `
        /**
         * @attribute my-attr
         */
        class MyElement extends HTMLElement {
            foo;

            constructor () {
                super();

                /**
                 * This is a property
                 * @attribute my-attr
                 */
                this.foo = "Bar";
            }
        }

        customElements.define("my-element", MyElement);
        `,
    });
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(
        members,
        [
            {
                kind: "property",
                propName: "foo",
                attrName: "my-attr",
                jsDoc: { description: "This is a property" },
                default: "Bar",
                type: () => ({ kind: "string" }),
                visibility: undefined,
                reflect: undefined,
                deprecated: undefined,
                required: undefined,
                typeHint: undefined,
            },
        ],
        analysis.checker,
    );
});

test("Property assignments in the constructor don't overwrite TypeScript modifiers", () => {
    using analysis = analyzeText({
        fileName: "test.ts",
        text: `
        class MyElement extends HTMLElement {
            private foo;

            constructor () {
                super();
                this.foo = "Bar";
            }
        }

        customElements.define("my-element", MyElement);
        `,
    });
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    assertHasMembers(
        members,
        [
            {
                kind: "property",
                propName: "foo",
                attrName: undefined,
                jsDoc: undefined,
                default: "Bar",
                type: () => ({ kind: "string" }),
                visibility: "private",
                reflect: undefined,
                deprecated: undefined,
                required: undefined,
                typeHint: undefined,
            },
        ],
        analysis.checker,
    );
});
