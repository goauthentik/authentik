import { analyzeText, type VirtualSourceFile } from "#index";
import { getComponentProp } from "#test/helpers/util";

import { expect, test } from "vitest";

function expectSingleCheckedMember(files: VirtualSourceFile[]): void {
    using analysis = analyzeText(files);
    const members = analysis.results[0]!.componentDefinitions[0]?.declaration?.members ?? [];

    expect(members).toHaveLength(1);
    expect(getComponentProp(members, "checked")).toBeTruthy();
}

const tagMap = (declaration: string) => `
declare global {
  interface HTMLElementTagNameMap {
    "checkable-element": ${declaration};
  }
}`;

test("Correctly extends interface with interface from different file", () => {
    expectSingleCheckedMember([
        {
            fileName: "main.ts",
            text: `import { Checked } from "./base.ts";\ninterface CheckableElement extends HTMLElement, Checked {}\n${tagMap("CheckableElement")}`,
        },
        {
            fileName: "base.ts",
            analyze: false,
            text: `export interface Checked { checked: boolean; }`,
        },
    ]);
});

test("Correctly extends interface with interface+value from different file", () => {
    expectSingleCheckedMember([
        {
            fileName: "main.ts",
            text: `import { Checked } from "./base.ts";\ninterface CheckableElement extends HTMLElement, Checked {}\n${tagMap("CheckableElement")}`,
        },
        {
            fileName: "base.ts",
            analyze: false,
            text: `interface Checked { checked: boolean; }\ndeclare const Checked: Checked;\nexport { Checked };`,
        },
    ]);
});

test("Correctly extends class with class from different file", () => {
    expectSingleCheckedMember([
        {
            fileName: "main.ts",
            text: `import { Checked } from "./base.ts";\nclass CheckableElement extends Checked {}\n${tagMap("CheckableElement")}`,
        },
        {
            fileName: "base.ts",
            analyze: false,
            text: `export class Checked { checked!: boolean; }`,
        },
    ]);
});

test("Correctly extends interface with interface from same file", () => {
    expectSingleCheckedMember([
        {
            fileName: "main.ts",
            text: `interface Checked { checked: boolean; }\ninterface CheckableElement extends HTMLElement, Checked {}\n${tagMap("CheckableElement")}\nexport {};`,
        },
    ]);
});

test("Correctly extends class with class from same file", () => {
    expectSingleCheckedMember([
        {
            fileName: "main.ts",
            text: `class Checked { checked!: boolean; }\nclass CheckableElement extends HTMLElement, Checked {}\n${tagMap("CheckableElement")}\nexport {};`,
        },
    ]);
});
