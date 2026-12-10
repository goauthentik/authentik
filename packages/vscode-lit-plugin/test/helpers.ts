/**
 * @file In-memory TypeScript 7 snapshots for service tests.
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { createFileSystemLayer } from "typescript/fs";
import {
    API,
    fileNameToDocumentURI,
    ModuleKind,
    ModuleResolutionKind,
    ScriptTarget,
} from "typescript/sync";
import { onTestFinished } from "vitest";

const root = fileURLToPath(new URL("./fixtures/", import.meta.url));

export const HTML_TAG = `const html = (strings: TemplateStringsArray, ...values: unknown[]) => ({ strings, values });\n`;

export interface Workspace {
    api: API;
    uri(fileName: string): string;
    fileName(fileName: string): string;
}

/**
 * Creates an API whose snapshots contain `files`, closed when the test ends.
 */
export function createWorkspace(files: Record<string, string>): Workspace & {
    snapshot: () => ReturnType<API["createSnapshot"]>;
} {
    const api = new API({ cwd: root });
    const entries = Object.entries(files).map(
        ([fileName, text]) => [resolve(root, fileName), text] as const,
    );

    onTestFinished(() => api.close());

    return {
        api,
        fileName: (fileName) => resolve(root, fileName),
        uri: (fileName) => fileNameToDocumentURI(resolve(root, fileName)),
        snapshot: () =>
            api.createSnapshot({
                fileSystem: createFileSystemLayer(entries),
                createPrograms: [
                    {
                        rootFiles: entries.map(([fileName]) => fileName),
                        compilerOptions: {
                            target: ScriptTarget.ES2022,
                            module: ModuleKind.Preserve,
                            moduleResolution: ModuleResolutionKind.Bundler,
                            strict: true,
                            skipLibCheck: true,
                        },
                    },
                ],
            }),
    };
}
