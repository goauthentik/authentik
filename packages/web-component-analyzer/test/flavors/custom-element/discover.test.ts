import { analyzeText } from "#index";

import { expect, test } from "vitest";

const tagNames = (text: string) => {
    using analysis = analyzeText(text);

    return analysis.results[0]!.componentDefinitions.map((definition) => definition.tagName);
};

test("Discovers elements defined using customElements.define", () => {
    expect(
        tagNames(
            `class MyElement extends HTMLElement {}\ncustomElements.define("my-element", MyElement);`,
        ),
    ).toEqual(["my-element"]);
});

test("Discovers elements defined using window.customElements.define", () => {
    expect(
        tagNames(
            `class MyElement extends HTMLElement {}\nwindow.customElements.define("my-element", MyElement);`,
        ),
    ).toEqual(["my-element"]);
});

test("Discovers only one element defined using multiple customElements.define", () => {
    expect(
        tagNames(`
        class MyElement extends HTMLElement {}
        customElements.define("my-element", MyElement);
        customElements.define("my-element", MyElement);
        customElements.define("my-element", MyElement);
        declare global {
            interface HTMLElementTagNameMap {
                "my-element": MyElement;
            }
        }
        export {};
    `),
    ).toEqual(["my-element"]);
});

test("Does not discover elements defined using custom define function", () => {
    expect(
        tagNames(`
        function define (tagName: string, elem: any) {}
        class MyElement extends HTMLElement {}
        define("my-element", MyElement);
    `),
    ).toEqual([]);
});

test("Discovers elements defined using customElements.define without string literal", () => {
    expect(
        tagNames(`
        class MyElement extends HTMLElement {
            static get tag() {
                return "my-element";
            }
        }
        customElements.define(MyElement.tag, MyElement);
    `),
    ).toEqual(["my-element"]);
});

test("Doesn't crash when encountering component declaration nodes that can't be resolved", () => {
    using analysis = analyzeText(`customElements.define("my-element", MyElement);`);
    const { componentDefinitions } = analysis.results[0]!;

    expect(componentDefinitions).toHaveLength(1);
    expect(componentDefinitions[0]!.tagName).toBe("my-element");
    expect(componentDefinitions[0]!.declaration).toBeUndefined();
});

test("Discovers declaration in other file", () => {
    using analysis = analyzeText([
        {
            fileName: "def.ts",
            text: `import { MyElement } from "./decl.ts";\ncustomElements.define("my-element", MyElement);`,
        },
        {
            fileName: "decl.ts",
            analyze: false,
            text: `
            /**
             * hello
             */
            export class MyElement extends HTMLElement {}`,
        },
    ]);
    const { componentDefinitions } = analysis.results[0]!;

    expect(componentDefinitions).toHaveLength(1);
    expect(componentDefinitions[0]!.tagName).toBe("my-element");
    expect(componentDefinitions[0]!.declaration?.jsDoc?.description).toBe("hello");
});

test("Correctly discovers multiple declarations", () => {
    using analysis = analyzeText({
        fileName: "test.d.ts",
        text: `
            interface MyElement extends HTMLElement {}
            declare var MyElement: {
                prototype: MyElement;
                new (): MyElement;
            };
            customElements.define("my-element", MyElement);
        `,
    });
    const [definition] = analysis.results[0]!.componentDefinitions;

    expect(definition?.tagName).toBe("my-element");
    expect(definition?.declaration?.members.some((member) => member.propName === "prototype")).toBe(
        false,
    );
    expect(definition?.declaration?.methods.some((method) => method.name === "new")).toBe(false);
});

test("Discovers elements using override syntax", () => {
    expect(
        tagNames(`
        class BaseElement extends HTMLElement {
            connectedCallback() {}
        }
        class MyElement extends BaseElement {
            override connectedCallback() {
                super.connectedCallback();
            }
        }
        customElements.define("my-element", MyElement);
    `),
    ).toEqual(["my-element"]);
});
