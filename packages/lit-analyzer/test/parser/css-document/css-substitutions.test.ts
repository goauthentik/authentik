import { CssDocument, findTaggedTemplates, VirtualAstCssDocument } from "#index";
import { compileFiles } from "#test/helpers/compile";

import { expect, test } from "vitest";

function cssText(testFile: string): string {
    const { sourceFile } = compileFiles(testFile);
    const [template] = findTaggedTemplates(sourceFile, ["css"]);

    return new CssDocument(new VirtualAstCssDocument(template!)).virtualDocument.text;
}

test.each([
    [
        "template followed by percent",
        "css`{ div { transform-origin: ${x}% ${y}%; } }`",
        "{ div { transform-origin: 0000% 0000%; } }",
    ],
    [
        "template last in css list",
        "css`{ div { border: 2px solid ${COLOR}; } }`",
        "{ div { border: 2px solid ________; } }",
    ],
    [
        "template first in css list",
        "css`{ div { border: ${WIDTH} solid #ffffff; } }`",
        "{ div { border: ________ solid #ffffff; } }",
    ],
    [
        "template middle in css list",
        "css`{ div { border: 2px ${STYLE} #ffffff; } }`",
        "{ div { border: 2px ________ #ffffff; } }",
    ],
    [
        "template css key-value pair",
        "css`{ div { ${unsafeCSS('color: red')}; } }`",
        "{ div { $_:_______________________; } }",
    ],
    [
        "template css value only",
        "css`{ div { color: ${unsafeCSS('red')}; } }`",
        "{ div { color: ___________________; } }",
    ],
    [
        "template css key only",
        "css`{ div { ${unsafeCSS('color')}: red; } }`",
        "{ div { $____________________: red; } }",
    ],
])("Substitute for %s", (_title, source, expected) => {
    expect(cssText(source)).toBe(expected);
});
