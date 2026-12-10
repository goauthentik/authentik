import { fileURLToPath } from "node:url";

import { AnalyzerSession } from "#index";

import type { Node } from "typescript/ast";
import {
    isPropertyDeclaration,
    isTaggedTemplateExpression,
    isTemplateExpression,
} from "typescript/ast/is";
import { SymbolFlags } from "typescript/sync";
import { expect, test } from "vitest";

const fixtures = fileURLToPath(new URL("./fixtures/", import.meta.url));

function collect<T extends Node>(root: Node, guard: (node: Node) => node is T): T[] {
    const found: T[] = [];
    const visit = (node: Node): void => {
        if (guard(node)) found.push(node);
        node.forEachChild(visit);
    };
    visit(root);
    return found;
}

test("resolves template binding types and checks assignability", () => {
    using session = new AnalyzerSession({ cwd: fixtures, projects: ["tsconfig.json"] });
    const file = session.sourceFile("el.ts");
    expect(file).toBeDefined();
    const { sourceFile, checker } = file!;

    const [template] = collect(sourceFile, isTaggedTemplateExpression);
    const literal = template!.template;
    if (!isTemplateExpression(literal)) throw new TypeError("Expected a template with bindings");
    const [countValue, labelValue] = checker.getTypeAtLocation(
        literal.templateSpans.map((span) => span.expression),
    );
    const [countProp, labelProp] = checker.getTypeAtLocation(
        collect(sourceFile, isPropertyDeclaration).map((property) => property.name),
    );

    expect(checker.typeToString(countProp!)).toBe("number");
    expect(checker.isTypeAssignableTo(countValue!, countProp!)).toBe(false);
    expect(checker.isTypeAssignableTo(labelValue!, labelProp!)).toBe(true);
});

test("looks up elements through HTMLElementTagNameMap", () => {
    using session = new AnalyzerSession({ cwd: fixtures, projects: ["tsconfig.json"] });
    const { sourceFile, checker } = session.sourceFile("el.ts")!;

    const map = checker.resolveName(
        "HTMLElementTagNameMap",
        SymbolFlags.Interface,
        sourceFile,
        false,
    );
    const entry = map && checker.getPropertyOfType(checker.getDeclaredTypeOfSymbol(map), "my-el");

    expect(entry && checker.typeToString(checker.getTypeOfSymbol(entry))).toBe("MyEl");
});

test("analyzes in-memory files layered over node_modules", () => {
    using session = new AnalyzerSession({
        cwd: fixtures,
        files: {
            "virtual.ts": `import { LitElement } from "lit"; export class V extends LitElement { n = 1; }`,
        },
    });
    const { sourceFile, checker } = session.sourceFile("virtual.ts")!;
    const symbol = checker.getSymbolAtLocation(sourceFile);
    const [exported] = checker.getExportsOfModule(symbol!);
    const base = checker.getBaseTypes(checker.getDeclaredTypeOfSymbol(exported!) as never);

    expect(base.map((type) => checker.typeToString(type))).toEqual(["LitElement"]);
});
