import { analyzeText } from "#index";
import { assertHasMembers } from "#test/helpers/util";

import { test } from "vitest";

const DECORATORS = `
declare function property(options?: unknown): PropertyDecorator;
declare function internalProperty(options?: unknown): PropertyDecorator;
declare function state(options?: unknown): PropertyDecorator;
`;

const membersOf = (analysis: ReturnType<typeof analyzeText>) =>
    analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

test("LitElement: Discovers properties from 'static get properties'", () => {
    using analysis = analyzeText(`
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        static get properties () {
            return {
                /**
                 * This is a comment
                 * @default hello 123
                 * @type {String}
                 */
                myProp: {type: String}
            }
        }
    }
    `);

    assertHasMembers(
        membersOf(analysis),
        [
            {
                kind: "property",
                propName: "myProp",
                attrName: "myProp",
                jsDoc: { description: "This is a comment" },
                default: "hello 123",
                typeHint: "String",
                type: () => ({ kind: "string" }),
                visibility: undefined,
                reflect: "to-property",
                deprecated: undefined,
                required: undefined,
            },
        ],
        analysis.checker,
    );
});

test("LitElement: Discovers properties from '@property'", () => {
    using analysis = analyzeText(`
    ${DECORATORS}
    const configVariable = {type: Number};
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        /**
         * This is a comment
         */
        @property({type: String, attribute: "my-prop"}) myProp: string = "hello";

        @property({attribute: false}) protected myProp2!: number;

        @property() myProp3;

        @property(configVariable) myProp4;
    }
    `);
    const unset = {
        deprecated: undefined,
        required: undefined,
        default: undefined,
        visibility: "public" as const,
    };

    assertHasMembers(
        membersOf(analysis),
        [
            {
                ...unset,
                kind: "property",
                propName: "myProp",
                attrName: "my-prop",
                jsDoc: { description: "This is a comment" },
                default: "hello",
                type: () => ({ kind: "string" }),
                meta: { type: { kind: "string" }, attribute: "my-prop" },
            },
            {
                ...unset,
                kind: "property",
                propName: "myProp2",
                attrName: undefined,
                type: () => ({ kind: "number" }),
                visibility: "protected",
                meta: { attribute: false },
            },
            {
                ...unset,
                kind: "property",
                propName: "myProp3",
                attrName: "myProp3",
                type: () => ({ kind: "any" }),
                meta: {},
            },
            {
                ...unset,
                kind: "property",
                propName: "myProp4",
                attrName: "myProp4",
                type: () => ({ kind: "number" }),
                meta: { type: { kind: "number" } },
            },
        ],
        analysis.checker,
    );
});

test.each(["internalProperty", "state"])(
    "LitElement: Discovers properties from '@%s'",
    (decorator) => {
        using analysis = analyzeText(`
    ${DECORATORS}
    /**
     * @element
     */
    class MyElement extends HTMLElement {
        /**
         * This is a comment
         */
        @${decorator}() myProp: string = "hello";

        @${decorator}() private myProp2!: number;
    }
    `);
        const state = {
            attrName: undefined,
            deprecated: undefined,
            required: undefined,
            meta: { attribute: false, state: true },
        };

        assertHasMembers(
            membersOf(analysis),
            [
                {
                    ...state,
                    kind: "property",
                    propName: "myProp",
                    jsDoc: { description: "This is a comment" },
                    default: "hello",
                    type: () => ({ kind: "string" }),
                    visibility: "public",
                },
                {
                    ...state,
                    kind: "property",
                    propName: "myProp2",
                    default: undefined,
                    type: () => ({ kind: "number" }),
                    visibility: "private",
                },
            ],
            analysis.checker,
        );
    },
);
