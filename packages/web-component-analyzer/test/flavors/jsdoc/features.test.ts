import { analyzeText } from "#index";

import { expect, test } from "vitest";

function declarationOf(text: string) {
    using analysis = analyzeText(text);

    return analysis.results[0]!.componentDefinitions[0]!.declaration!;
}

const element = (tags: string) => `
/**
 * @element
${tags
    .split("\n")
    .map((line) => ` * ${line}`)
    .join("\n")}
 */
class MyElement extends HTMLElement {}
`;

test("jsdoc: Discovers css parts with @csspart", () => {
    const { cssParts } = declarationOf(element("@csspart thumb - This is a comment"));

    expect(cssParts).toHaveLength(1);
    expect(cssParts[0]!.name).toBe("thumb");
    expect(cssParts[0]!.jsDoc?.description).toBe("This is a comment");
});

test.each(["cssprop", "cssproperty"])("jsdoc: Discovers css properties with @%s", (tag) => {
    const { cssProperties } = declarationOf(
        element(`@${tag} --this-is-a-css-prop  - This is a comment`),
    );

    expect(cssProperties).toHaveLength(1);
    expect(cssProperties[0]!.name).toBe("--this-is-a-css-prop");
    expect(cssProperties[0]!.jsDoc?.description).toBe("This is a comment");
});

test("jsdoc: Discovers css properties with @cssproperty and default", () => {
    const { cssProperties } = declarationOf(
        element("@cssproperty [--element-color=red] - This is a comment"),
    );

    expect(cssProperties).toHaveLength(1);
    expect(cssProperties[0]!.name).toBe("--element-color");
    expect(cssProperties[0]!.default).toBe("red");
    expect(cssProperties[0]!.jsDoc?.description).toBe("This is a comment");
});

test("jsdoc: Discovers slots with @slot", () => {
    const { slots } = declarationOf(element("@slot myslot - This is a comment"));

    expect(slots).toHaveLength(1);
    expect(slots[0]!.name).toBe("myslot");
    expect(slots[0]!.jsDoc?.description).toBe("This is a comment");
});

test("jsdoc: Discovers unnamed slots with @slot", () => {
    const { slots } = declarationOf(element("@slot - This is a comment"));

    expect(slots).toHaveLength(1);
    expect(slots[0]!.name).toBeUndefined();
    expect(slots[0]!.jsDoc?.description).toBe("This is a comment");
});

test("jsdoc: Discovers permitted tag names on @slot", () => {
    const { slots } = declarationOf(element(`@slot {"div"|"span"} myslot1\n@slot {"li"} myslot2`));

    expect(slots[0]!.permittedTagNames).toEqual(["div", "span"]);
    expect(slots[1]!.permittedTagNames).toEqual(["li"]);
});

test("jsdoc: Correctly discovers the description in the jsdoc", () => {
    const declaration = declarationOf(`
    /**
     * layout to full document height as follows:
     * \`\`\`
     * \\@media screen {
     *   html, body {
     *     height: 100%;
     *   }
     * }
     * \`\`\`
     * This is an example
     * @element
     */
    class MyElement extends HTMLElement {}
    `);

    expect([
        "layout to full document height as follows:\n```\n@media screen {\n  html, body {\n    height: 100%;\n  }\n}\n```\nThis is an example",
        "layout to full document height as follows:\n```\n@media screen {\n   html, body {\n     height: 100%;\n   }\n}\n```\nThis is an example",
    ]).toContain(declaration.jsDoc?.description);
});

test("jsdoc: Discovers global features on HTMLElement", () => {
    using analysis = analyzeText(
        {
            fileName: "test.d.ts",
            text: `
            declare global {
              /**
               * @fires my-event
               * @csspart my-part
               */
              interface HTMLElement {}
            }
            export {};
            `,
        },
        { config: { analyzeGlobalFeatures: true } },
    );
    const { globalFeatures } = analysis.results[0]!;

    expect(globalFeatures?.cssParts[0]?.name).toBe("my-part");
    expect(globalFeatures?.events[0]?.name).toBe("my-event");
});
