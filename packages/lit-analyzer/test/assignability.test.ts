import { fileURLToPath } from "node:url";

import { isAssignable, typeToString, withStringCoercion } from "#typing/assignability";

import { AnalyzerSession, type HintType } from "@goauthentik/web-component-analyzer";

import type { Node } from "typescript/ast";
import { isVariableDeclaration } from "typescript/ast/is";
import type { Checker, Type } from "typescript/sync";
import { afterAll, describe, expect, test } from "vitest";

const session = new AnalyzerSession({
    cwd: fileURLToPath(new URL(".", import.meta.url)),
    files: {
        "types.ts": `
            declare const num: number;
            declare const str: string;
            declare const bool: boolean;
            declare const obj: { x: number };
            declare const fn: () => void;
            declare const choice: "a" | "b";
            declare const maybe: string | undefined;
            declare const empty: "";
            declare const digits: "123";
            declare const word: "abc";
            declare const yes: true;
            declare const flag: "true" | "false";
            declare const objectish: "[object Object]" | number;
            declare const anything: any;
            export {};
        `,
    },
});

afterAll(() => session[Symbol.dispose]());

const { sourceFile, checker } = session.sourceFile("types.ts")!;

const types = new Map<string, Type>();
const visit = (node: Node): void => {
    if (isVariableDeclaration(node))
        types.set(node.name.getText(), checker.getTypeAtLocation(node.name));
    node.forEachChild(visit);
};
visit(sourceFile);

const t = (name: string): Type => types.get(name)!;
const plain = (target: Type | HintType, source: Type | HintType, c: Checker = checker) =>
    isAssignable(c, target, source);
const coerced = (target: Type | HintType, source: Type | HintType) =>
    isAssignable(checker, target, source, withStringCoercion);

describe("plain assignability", () => {
    test("checker types", () => {
        expect(plain(t("num"), t("num"))).toBe(true);
        expect(plain(t("num"), t("str"))).toBe(false);
        expect(plain(t("str"), t("choice"))).toBe(true);
        expect(plain(t("choice"), t("str"))).toBe(false);
        expect(plain(t("str"), t("maybe"))).toBe(false);
        expect(plain(t("maybe"), t("str"))).toBe(true);
    });

    test("any is assignable both ways", () => {
        expect(plain(t("num"), t("anything"))).toBe(true);
        expect(plain(t("anything"), t("obj"))).toBe(true);
    });

    test("hint targets", () => {
        expect(plain({ kind: "number" }, t("num"))).toBe(true);
        expect(plain({ kind: "number" }, t("str"))).toBe(false);
        expect(
            plain(
                {
                    kind: "union",
                    types: [
                        { kind: "literal", value: "a" },
                        { kind: "literal", value: "b" },
                    ],
                },
                t("choice"),
            ),
        ).toBe(true);
        expect(plain({ kind: "literal", value: "a" }, t("choice"))).toBe(false);
        expect(plain({ kind: "object" }, t("obj"))).toBe(true);
        expect(plain({ kind: "array", element: { kind: "string" } }, t("num"))).toBe(false);
    });
});

describe("attribute string coercion", () => {
    test("numeric strings satisfy number", () => {
        expect(coerced(t("num"), t("digits"))).toBe(true);
        expect(coerced(t("num"), t("word"))).toBe(false);
    });

    test("the empty string satisfies true", () => {
        expect(coerced(t("yes"), t("empty"))).toBe(true);
        // Matches the old analyzer: Number("") is 0.
        expect(coerced(t("num"), t("empty"))).toBe(true);
        expect(coerced(t("choice"), t("empty"))).toBe(false);
    });

    test("booleans stringify to 'true' | 'false'", () => {
        expect(coerced(t("flag"), t("bool"))).toBe(true);
        expect(coerced(t("choice"), t("bool"))).toBe(false);
    });

    test("objects stringify to '[object Object]'", () => {
        expect(coerced(t("objectish"), t("obj"))).toBe(true);
        expect(coerced(t("num"), t("obj"))).toBe(false);
    });
});

test("typeToString prints hints and checker types", () => {
    expect(typeToString(checker, t("choice"))).toBe('"a" | "b"');
    expect(
        typeToString(checker, {
            kind: "union",
            types: [
                { kind: "array", element: { kind: "number" } },
                { kind: "literal", value: "x" },
            ],
        }),
    ).toBe('number[] | "x"');
});
