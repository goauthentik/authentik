/**
 * @file Collects the files, and the definitions in them, reachable from a source file.
 */

import {
    type CachedImports,
    fileListOf,
    visitIndirectImportsFromSourceFile,
} from "#parse/dependencies/visit-dependencies";

import type { SourceFile } from "typescript/ast";
import type { Program } from "typescript/sync";

export interface ParseImportsOptions {
    program: Program;
    maxExternalDepth?: number;
    maxInternalDepth?: number;
    /**
     * Defaults to {@linkcode Program.isSourceFileFromExternalLibrary}.
     */
    isExternalLibrary?(file: SourceFile): boolean;
}

export interface ParseDependenciesOptions<T> extends ParseImportsOptions {
    getDefinitionsInFile(file: SourceFile): Iterable<T>;
}

export const DEFAULT_MAX_EXTERNAL_DEPTH = 1;
export const DEFAULT_MAX_INTERNAL_DEPTH = Infinity;

const DIRECT_IMPORT_CACHE = new WeakMap<SourceFile, CachedImports>();
const IMPORTED_SOURCE_FILES_CACHE = new WeakMap<
    SourceFile,
    { fileList: string; files: Set<SourceFile> }
>();

/**
 * Definitions found in every file reachable from `sourceFile`.
 */
export function parseDependencies<T>(
    sourceFile: SourceFile,
    options: ParseDependenciesOptions<T>,
): T[] {
    const definitions = new Set<T>();

    for (const file of importedFilesOf(sourceFile, options)) {
        for (const definition of options.getDefinitionsInFile(file)) {
            definitions.add(definition);
        }
    }

    return Array.from(definitions);
}

/**
 * The files reachable from `sourceFile`, reused while each is unchanged and no file was
 * added or removed.
 */
function importedFilesOf(sourceFile: SourceFile, options: ParseImportsOptions): Set<SourceFile> {
    const { program } = options;
    const fileList = fileListOf(program);
    const cached = IMPORTED_SOURCE_FILES_CACHE.get(sourceFile);

    if (
        cached?.fileList === fileList &&
        [...cached.files].every((file) => program.getSourceFile(file.fileName) === file)
    ) {
        return cached.files;
    }

    const files = parseAllIndirectImports(sourceFile, options);

    IMPORTED_SOURCE_FILES_CACHE.set(sourceFile, { fileList, files });

    return files;
}

/**
 * Every file reachable from `sourceFile`, including itself.
 */
export function parseAllIndirectImports(
    sourceFile: SourceFile,
    {
        program,
        maxExternalDepth = DEFAULT_MAX_EXTERNAL_DEPTH,
        maxInternalDepth = DEFAULT_MAX_INTERNAL_DEPTH,
        isExternalLibrary,
    }: ParseImportsOptions,
): Set<SourceFile> {
    const importedSourceFiles = new Set<SourceFile>();

    visitIndirectImportsFromSourceFile(sourceFile, {
        program,
        directImportCache: DIRECT_IMPORT_CACHE,
        maxExternalDepth,
        maxInternalDepth,
        isExternalLibrary:
            isExternalLibrary ?? ((file) => program.isSourceFileFromExternalLibrary(file)),
        emitIndirectImport(file) {
            if (importedSourceFiles.has(file)) return false;

            importedSourceFiles.add(file);

            return true;
        },
    });

    return importedSourceFiles;
}
