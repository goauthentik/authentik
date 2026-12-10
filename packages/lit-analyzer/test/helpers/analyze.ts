/**
 * @file Runs the analyzer over in-memory files for rule tests.
 */

import { LitAnalyzer } from "#analyzer";
import type { LitAnalyzerRuleId, LitAnalyzerUserConfig } from "#config";
import { compileFiles, type TestFile } from "#test/helpers/compile";
import type { LitDiagnostic } from "#types/diagnostic";

import { expect } from "vitest";

export function getDiagnostics(
    input: readonly (TestFile | string)[] | TestFile | string,
    config: LitAnalyzerUserConfig = {},
): { diagnostics: LitDiagnostic[] } {
    const { program, sourceFile } = compileFiles(input);
    const checker = program.getProject().checker;
    const analyzer = new LitAnalyzer({ program, checker, config });

    return { diagnostics: analyzer.getDiagnosticsInFile(sourceFile) };
}

const describe = (diagnostics: readonly LitDiagnostic[]) =>
    diagnostics.map((diagnostic) => `${diagnostic.source}: ${diagnostic.message}`);

export function hasDiagnostic(
    diagnostics: readonly LitDiagnostic[],
    ruleId: LitAnalyzerRuleId,
): void {
    expect(describe(diagnostics)).toHaveLength(1);
    expect(diagnostics[0]!.source).toBe(ruleId);
}

export function hasNoDiagnostics(diagnostics: readonly LitDiagnostic[]): void {
    expect(describe(diagnostics)).toEqual([]);
}

export function makeElement({
    properties = [],
    slots = [],
}: {
    properties?: string[];
    slots?: string[];
}): TestFile {
    return {
        fileName: "my-element.ts",
        text: `
        /**
${slots.map((slot) => `         * @slot ${slot}`)}
         */
        class MyElement extends HTMLElement {
            ${properties.map((prop) => `@property() ${prop}`).join("\n")}
        };
        customElements.define("my-element", MyElement);
        `,
    };
}
