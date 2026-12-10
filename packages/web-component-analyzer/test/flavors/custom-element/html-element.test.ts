import {
    analyzeHTMLElement,
    analyzeSourceFile,
    analyzeText,
    type ComponentHeritageClause,
} from "#index";
import { getComponentProp } from "#test/helpers/util";

import { expect, test } from "vitest";

function getAllInheritedNames(
    clauses: readonly ComponentHeritageClause[],
    names = new Set<string>(),
): Set<string> {
    for (const clause of clauses) {
        names.add(clause.identifier.getText());
        if (clause.declaration) getAllInheritedNames(clause.declaration.heritageClauses, names);
    }

    return names;
}

test("analyzeHTMLElement returns correct result", () => {
    using analysis = analyzeText("export {};");
    const result = analyzeHTMLElement(analysis);

    expect(result).toBeDefined();

    const inherited = getAllInheritedNames(result!.heritageClauses);

    for (const name of ["GlobalEventHandlers", "EventTarget", "Node", "ElementContentEditable"]) {
        expect(inherited, name).toContain(name);
    }

    expect(getComponentProp(result!.members, "contentEditable")).toBeTruthy();
    expect(getComponentProp(result!.members, "baseURI")).toBeTruthy();
    expect(result!.methods.find((method) => method.name === "addEventListener")).toBeTruthy();
});

test("analyzeSourceFile on lib.dom.d.ts returns correct result", () => {
    using analysis = analyzeText("export {};");
    const { program, checker } = analysis;
    const libDom = program
        .getSourceFileNames()
        .find((fileName) => fileName.endsWith("/lib.dom.d.ts"));
    const sourceFile = libDom ? program.getSourceFile(libDom) : undefined;

    expect(sourceFile).toBeDefined();

    const result = analyzeSourceFile(sourceFile!, {
        program,
        checker,
        config: {
            features: ["event", "member", "slot", "csspart", "cssproperty"],
            analyzeGlobalFeatures: false,
            analyzeDefaultLib: true,
            analyzeDependencies: true,
            analyzeAllDeclarations: false,
            excludedDeclarationNames: ["HTMLElement"],
        },
    });
    const script = result.componentDefinitions.find(
        (definition) => definition.tagName === "script",
    );
    const src = script?.declaration?.members.find((member) => member.propName === "src");

    expect(src).toBeDefined();
    expect([undefined, "public"]).toContain(src!.visibility);
});
