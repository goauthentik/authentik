import { analyzeText } from "#index";
import { findChildren } from "#util/ast";
import { resolveNodeValue } from "#util/resolve-node-value";

import { isTypeAliasDeclaration, isVariableDeclaration } from "typescript/ast/is";
import { expect, test } from "vitest";

test("resolveNodeValue returns correct values", () => {
    using analysis = analyzeText(`
const a = [1, 2, 3, -1, -2, -3];
const b = -1;
const c = +1;
const d = "hello";
const e = true;
const f = { foo: "foo", bar: true };
const g = a;
export {};
    `);
    const { checker, results } = analysis;
    const expected: Record<string, unknown> = {
        a: [1, 2, 3, -1, -2, -3],
        b: -1,
        c: 1,
        d: "hello",
        e: true,
        f: { foo: "foo", bar: true },
        g: [1, 2, 3, -1, -2, -3],
    };
    let count = 0;

    findChildren(results[0]!.sourceFile, isVariableDeclaration, ({ initializer, name }) => {
        count++;
        expect(resolveNodeValue(initializer, { checker })?.value, name.getText()).toEqual(
            expected[name.getText()],
        );
    });

    expect(count).toBe(7);
});

test("resolveNodeValue resolves type literals", () => {
    using analysis = analyzeText(`
type StringLiteral = "popsicles";
type AliasedLiteral = StringLiteral;
export {};
    `);
    const { checker, results } = analysis;
    let count = 0;

    findChildren(results[0]!.sourceFile, isTypeAliasDeclaration, ({ name, type }) => {
        count++;
        expect(resolveNodeValue(type, { checker })?.value, name.getText()).toBe("popsicles");
    });

    expect(count).toBe(2);
});
