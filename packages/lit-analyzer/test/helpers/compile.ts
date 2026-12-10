/**
 * @file Compiles in-memory files with the TypeScript 7 API for tests.
 */

import { relative } from "node:path";
import { fileURLToPath } from "node:url";

import { AnalyzerSession } from "@goauthentik/web-component-analyzer";

import type { Node, SourceFile, TaggedTemplateExpression } from "typescript/ast";
import { isTaggedTemplateExpression } from "typescript/ast/is";
import { ModuleKind, ModuleResolutionKind, type Program } from "typescript/sync";
import { onTestFinished } from "vitest";

export const fixtures = fileURLToPath(new URL("../fixtures/", import.meta.url));

export interface TestFile {
    fileName?: string;
    text: string;
    entry?: boolean;
}

export interface Compiled {
    program: Program;
    sourceFile: SourceFile;
    /**
     * Path relative to the session root.
     */
    relativeName(file: SourceFile): string;
}

let counter = 0;

/**
 * Compiles files into a session that is disposed when the current test ends.
 *
 * Bare specifiers map to the session root, so `import "file1"` resolves to `file1.ts`.
 */
export function compileFiles(input: readonly (TestFile | string)[] | TestFile | string): Compiled {
    const files = (Array.isArray(input) ? input : [input]).map((file: TestFile | string) =>
        typeof file === "string"
            ? { text: file, fileName: `auto-generated-${counter++}.ts`, entry: true }
            : { ...file, fileName: file.fileName ?? `auto-generated-${counter++}.ts` },
    );

    const session = new AnalyzerSession({
        cwd: fixtures,
        files: Object.fromEntries(files.map((file) => [file.fileName, file.text])),
        compilerOptions: {
            module: ModuleKind.Preserve,
            moduleResolution: ModuleResolutionKind.Bundler,
            paths: { "*": ["./*"] },
        },
    });

    onTestFinished(() => session[Symbol.dispose]());

    const entry = files.find((file) => file.entry) ?? files[0]!;
    const result = session.sourceFile(entry.fileName);

    if (!result) throw new Error(`${entry.fileName} is not in the program`);

    return {
        program: result.program,
        sourceFile: result.sourceFile,
        relativeName: (file) => relative(fixtures, file.fileName),
    };
}

export function findTaggedTemplate(node: Node): TaggedTemplateExpression | undefined {
    if (isTaggedTemplateExpression(node)) return node;

    return node.forEachChild(findTaggedTemplate);
}
