import { analyzeText } from "#index";

import { expect, test } from "vitest";

function tagNames(text: string): string[] {
    using analysis = analyzeText(text);

    return analysis.results[0]!.componentDefinitions.map((definition) => definition.tagName);
}

test("jsdoc: Discovers custom elements with @element", () => {
    expect(
        tagNames(`/**\n * @element my-element\n */\nclass MyElement extends HTMLElement {}`),
    ).toEqual(["my-element"]);
});

test("jsdoc: Discovers custom elements with @element but without tag name", () => {
    expect(tagNames(`/**\n * @element\n */\nclass MyElement extends HTMLElement {}`)).toEqual([""]);
});

test("jsdoc: Discovers custom elements with multiline @element", () => {
    expect(
        tagNames(
            `/**\n * @element my-element\n * \`This is a multiline element\`\n */\nclass MyElement extends HTMLElement {}`,
        ),
    ).toEqual(["my-element"]);
});
