import { isFacadeModule, parseAllIndirectImports, type ParseImportsOptions } from "#index";
import { compileFiles, type TestFile } from "#test/helpers/compile";

import type { SourceFile } from "typescript/ast";
import { expect, test } from "vitest";

type DepthOptions = Pick<ParseImportsOptions, "maxExternalDepth" | "maxInternalDepth">;

/**
 * Sorted relative names of every file reachable from the entry file.
 */
function importedFileNames(files: TestFile[], options: DepthOptions = {}): string[] {
    const { program, sourceFile, relativeName } = compileFiles(files);
    const imports = parseAllIndirectImports(sourceFile, {
        program,
        ...options,
        // Mirrors the old harness, which treated any node_modules path as external.
        isExternalLibrary: (file: SourceFile) => relativeName(file).includes("node_modules"),
    });

    return Array.from(imports, relativeName).sort();
}

test("Correctly finds all imports in a file", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: `` },
        { fileName: "file2.ts", text: `` },
        { fileName: "file3.ts", text: `` },
        { fileName: "file4.ts", text: `` },
        {
            fileName: "file5.ts",
            text: `
                import "file1";
                import * as f2 from "file2";
                import { } from "file3";

                (async () => {
                    await import("file4");
                })();
            `,
            entry: true,
        },
    ]);

    expect(names).toEqual(["file1.ts", "file2.ts", "file3.ts", "file4.ts", "file5.ts"]);
});

test("Correctly follows all project-internal imports with (default) maxInternalDepth=Infinity", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: ` ` },
        { fileName: "file2.ts", text: `import * from "file1"` },
        { fileName: "file3.ts", text: `import * from "file2"` },
        { fileName: "file4.ts", text: `import * from "file3"` },
        { fileName: "file5.ts", text: `import * from "file4"`, entry: true },
    ]);

    expect(names).toEqual(["file1.ts", "file2.ts", "file3.ts", "file4.ts", "file5.ts"]);
});

test("Correctly follows project-internal imports with maxInternalDepth=1", () => {
    const names = importedFileNames(
        [
            { fileName: "file1.ts", text: `export class MyClass { }` },
            { fileName: "file2.ts", text: `import * from "file1";export class MyClass { }` },
            {
                fileName: "file3.ts",
                text: `import * from "file2";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1 },
    );

    expect(names).toEqual(["file2.ts", "file3.ts"]);
});

test("Correctly follows project-internal imports with maxInternalDepth=5", () => {
    const names = importedFileNames(
        [
            { fileName: "file1.ts", text: `export class MyClass { }` },
            { fileName: "file2.ts", text: `import * from "file1";export class MyClass { }` },
            { fileName: "file3.ts", text: `import * from "file2";export class MyClass { }` },
            { fileName: "file4.ts", text: `import * from "file3";export class MyClass { }` },
            { fileName: "file5.ts", text: `import * from "file4";export class MyClass { }` },
            { fileName: "file6.ts", text: `import * from "file5";export class MyClass { }` },
            {
                fileName: "file7.ts",
                text: `import * from "file6";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 5 },
    );

    expect(names).toEqual(["file2.ts", "file3.ts", "file4.ts", "file5.ts", "file6.ts", "file7.ts"]);
});

test("Correctly follows project-external imports with maxExternalDepth=1", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file3.ts",
                text: `import * from "./file2";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxExternalDepth: 1 },
    );

    expect(names).toEqual(["node_modules/file2.ts", "node_modules/file3.ts"]);
});

test("Correctly follows project-external imports with maxExternalDepth=5", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file3.ts",
                text: `import * from "./file2";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file4.ts",
                text: `import * from "./file3";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file5.ts",
                text: `import * from "./file4";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file6.ts",
                text: `import * from "./file5";export class MyClass { }`,
            },
            {
                fileName: "node_modules/file7.ts",
                text: `import * from "./file6";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxExternalDepth: 5 },
    );

    expect(names).toEqual([
        "node_modules/file2.ts",
        "node_modules/file3.ts",
        "node_modules/file4.ts",
        "node_modules/file5.ts",
        "node_modules/file6.ts",
        "node_modules/file7.ts",
    ]);
});

test("Correctly resets depth when going from internal to external module with maxInternalDepth=1", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            {
                fileName: "file3.ts",
                text: `import * from "./node_modules/file2";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1 },
    );

    expect(names).toEqual(["file3.ts", "node_modules/file2.ts"]);
});

test("Correctly resets depth when going from internal to external module with maxInternalDepth=2", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            {
                fileName: "file3.ts",
                text: `import * from "./node_modules/file2";export class MyClass { }`,
            },
            {
                fileName: "file4.ts",
                text: `import * from "./file3";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 2 },
    );

    expect(names).toEqual(["file3.ts", "file4.ts", "node_modules/file2.ts"]);
});

test("Correctly resets depth when going from internal to external module when first external module is a facade module", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            { fileName: "node_modules/file3.ts", text: `import * from "./file2"` },
            {
                fileName: "file4.ts",
                text: `import * from "./node_modules/file3";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1 },
    );

    expect(names).toEqual(["file4.ts", "node_modules/file2.ts", "node_modules/file3.ts"]);
});

test("Correctly follows modules when going from internal to external module when second external module is a facade module", () => {
    const names = importedFileNames(
        [
            { fileName: "node_modules/file1.ts", text: `export class MyClass { }` },
            {
                fileName: "node_modules/file2.ts",
                text: `import * from "./file1";export class MyClass { }`,
            },
            { fileName: "node_modules/file3.ts", text: `import * from "./file2"` },
            {
                fileName: "node_modules/file4.ts",
                text: `import * from "./file3";export class MyClass { }`,
            },
            {
                fileName: "file5.ts",
                text: `import * from "./node_modules/file4";export class MyClass { }`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1, maxExternalDepth: 2 },
    );

    expect(names).toEqual([
        "file5.ts",
        "node_modules/file2.ts",
        "node_modules/file3.ts",
        "node_modules/file4.ts",
    ]);
});

test("Correctly handles recursive imports", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: `import * from "file3"` },
        { fileName: "file2.ts", text: `import * from "file1"` },
        { fileName: "file3.ts", text: `import * from "file2"`, entry: true },
    ]);

    expect(names).toEqual(["file1.ts", "file2.ts", "file3.ts"]);
});

test("Correctly follows both exports and imports", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: `` },
        { fileName: "file2.ts", text: `export * from "file1"` },
        { fileName: "file3.ts", text: `import * from "file2"`, entry: true },
    ]);

    expect(names).toEqual(["file1.ts", "file2.ts", "file3.ts"]);
});

test("Correctly identifies facade modules", () => {
    const { program } = compileFiles([
        { fileName: "file1.ts", text: `export class MyClass { }` },
        { fileName: "file2.ts", text: `export * from "file1";` },
        { fileName: "file3.ts", text: `import * from "file1";` },
        { fileName: "file4.ts", text: `import * from "file1"; export * from "file2";` },
        { fileName: "file5.ts", text: `import * from "file2"; export class MyClass { }"` },
    ]);
    const facade = (name: string) =>
        isFacadeModule(program.getSourceFile(`${program.getCurrentDirectory()}/${name}`)!);

    expect(facade("file1.ts")).toBe(false);
    expect(facade("file2.ts")).toBe(true);
    expect(facade("file3.ts")).toBe(true);
    expect(facade("file4.ts")).toBe(true);
    expect(facade("file5.ts")).toBe(false);
});

test("Correctly follows facade modules one level", () => {
    const names = importedFileNames(
        [
            { fileName: "file1.ts", text: `export class MyClass { }` },
            { fileName: "file2.ts", text: `import * from "file1"; export class MyClass { }` },
            { fileName: "file3.ts", text: `import * from "file2";` },
            {
                fileName: "file4.ts",
                text: `import * from "file3"; export class MyClass { }"`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1 },
    );

    expect(names).toEqual(["file2.ts", "file3.ts", "file4.ts"]);
});

test("Correctly follows facade modules multiple levels", () => {
    const names = importedFileNames(
        [
            { fileName: "file0.ts", text: `export class MyClass { }` },
            { fileName: "file1.ts", text: `export * from "file0"; export class MyClass { }` },
            { fileName: "file2.ts", text: `export * from "file1";` },
            { fileName: "file3.ts", text: `import * from "file2";` },
            {
                fileName: "file4.ts",
                text: `import * from "file3"; export class MyClass { }"`,
                entry: true,
            },
        ],
        { maxInternalDepth: 1 },
    );

    expect(names).toEqual(["file1.ts", "file2.ts", "file3.ts", "file4.ts"]);
});

test("Ignores type-only imports in a file", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: `` },
        { fileName: "file2.ts", text: `import type { MyElement } from "./file1";`, entry: true },
    ]);

    expect(names).toEqual(["file2.ts"]);
});

test("Ignores type-only exports in a file", () => {
    const names = importedFileNames([
        { fileName: "file1.ts", text: `` },
        { fileName: "file2.ts", text: `export type { MyElement } from "./file1";`, entry: true },
    ]);

    expect(names).toEqual(["file2.ts"]);
});
