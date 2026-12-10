import { analyzeText } from "#index";

import { expect, test } from "vitest";

const DECORATOR = `declare function customElement(name: string): ClassDecorator;\n`;

function tagNames(text: string): string[] {
    using analysis = analyzeText(DECORATOR + text);

    return analysis.results[0]!.componentDefinitions.map((definition) => definition.tagName);
}

test("LitElement: Discovers elements defined using @customElement decorator", () => {
    expect(
        tagNames(`@customElement("my-element")\nclass MyElement extends HTMLElement {}`),
    ).toEqual(["my-element"]);
});

test("LitElement: Discovers @customElement(stringConstant)", () => {
    expect(
        tagNames(
            `const str = 'string-constant';\n@customElement(str)\nclass MyElement extends HTMLElement {}`,
        ),
    ).toEqual(["string-constant"]);
});

test("LitElement: Doesn't discover @customElement(stringVariable)", () => {
    expect(
        tagNames(
            `function defineElem(str: string) {\n@customElement(str)\nclass MyElement extends HTMLElement {}\n}`,
        ),
    ).toEqual([]);
});
