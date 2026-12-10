import { analyzeText } from "#index";
import { assertHasMembers } from "#test/helpers/util";

import { expect, test } from "vitest";

test("Discovers global members on HTMLElement", () => {
    using analysis = analyzeText(
        {
            fileName: "test.d.ts",
            text: `
            declare global {
              /**
               * @attr anAttr
               * @prop aProp
               */
              interface HTMLElement {
                "mdc-dialog-action": string;
                myProp: boolean;
              }
            }
            export {};
            `,
        },
        { config: { analyzeGlobalFeatures: true } },
    );

    assertHasMembers(
        analysis.results[0]!.globalFeatures?.members ?? [],
        [
            { kind: "property", propName: "mdc-dialog-action", type: () => ({ kind: "string" }) },
            { kind: "property", propName: "myProp", type: () => ({ kind: "boolean" }) },
            { kind: "property", propName: "aProp" },
            { kind: "attribute", attrName: "anAttr" },
        ],
        analysis.checker,
    );
});

test("Discovers global events on HTMLElementEventMap and HTMLElement", () => {
    using analysis = analyzeText(
        {
            fileName: "test.d.ts",
            text: `
            declare global {
              /**
               * @fires update
               */
              interface HTMLElement {}
              interface HTMLElementEventMap {
                "change": CustomEvent;
              }
            }
            export {};
            `,
        },
        { config: { analyzeGlobalFeatures: true } },
    );

    expect(analysis.results[0]!.globalFeatures?.events.map((event) => event.name)).toEqual([
        "update",
        "change",
    ]);
});
