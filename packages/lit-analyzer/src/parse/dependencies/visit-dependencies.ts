/**
 * @file Walks the import graph of a source file.
 */

import { type Node, type SourceFile, type StringLiteralLikeNode, SyntaxKind } from "typescript/ast";
import {
    isCallExpression,
    isExportDeclaration,
    isImportDeclaration,
    isSourceFile,
    isStringLiteral,
    isStringLiteralLikeNode,
} from "typescript/ast/is";
import type { Program } from "typescript/sync";

/**
 * A file's resolved imports, valid while the program's file list is unchanged.
 */
export interface CachedImports {
    fileList: string;
    imports: Set<SourceFile>;
}

const FILE_LISTS = new WeakMap<Program, string>();

// Adding or removing a file can change how an unchanged import resolves.
export function fileListOf(program: Program): string {
    let fileList = FILE_LISTS.get(program);

    if (fileList === undefined) {
        fileList = program.getSourceFileNames().join("\n");
        FILE_LISTS.set(program, fileList);
    }

    return fileList;
}

export interface VisitDependenciesContext {
    program: Program;
    directImportCache: WeakMap<SourceFile, CachedImports>;
    emitIndirectImport(file: SourceFile): boolean;
    isExternalLibrary(file: SourceFile): boolean;
    depth?: number;
    maxExternalDepth?: number;
    maxInternalDepth?: number;
}

/**
 * Visits every file reachable from `sourceFile`, stopping where
 * `emitIndirectImport` returns false or the depth limit is reached.
 */
export function visitIndirectImportsFromSourceFile(
    sourceFile: SourceFile,
    context: VisitDependenciesContext,
): void {
    const currentDepth = context.depth ?? 0;

    if (!context.emitIndirectImport(sourceFile)) return;

    const inExternal = context.isExternalLibrary(sourceFile);
    const maxDepth = inExternal ? context.maxExternalDepth : context.maxInternalDepth;

    if (currentDepth >= (maxDepth ?? Infinity)) return;

    for (const file of getDirectImports(sourceFile, context)) {
        // Entering node_modules from the project restarts the depth count.
        let depth = !inExternal && context.isExternalLibrary(file) ? 1 : currentDepth + 1;

        // Facade modules do not count towards depth.
        if (isFacadeModule(file)) depth--;

        visitIndirectImportsFromSourceFile(file, { ...context, depth });
    }
}

function getDirectImports(
    sourceFile: SourceFile,
    { program, directImportCache }: VisitDependenciesContext,
): Set<SourceFile> {
    const fileList = fileListOf(program);
    const cached = directImportCache.get(sourceFile);

    if (cached?.fileList === fileList) {
        // Swap in the program's current source files.
        const updated = new Set<SourceFile>();

        for (const file of cached.imports) {
            const current = program.getSourceFile(file.fileName);

            if (current) updated.add(current);
        }

        return updated;
    }

    const directImports = new Set<SourceFile>();

    visitDirectImports(sourceFile, (specifier) => {
        const resolved = program.getResolvedModuleFromModuleSpecifier(
            specifier,
            sourceFile.fileName,
        );
        const file = resolved && program.getSourceFile(resolved.resolvedFileName);

        if (file) directImports.add(file);
    });

    directImportCache.set(sourceFile, { fileList, imports: directImports });

    return directImports;
}

/**
 * Emits the module specifier of each value import, re-export and dynamic import.
 */
function visitDirectImports(node: Node, emit: (specifier: StringLiteralLikeNode) => void): void {
    if (isImportDeclaration(node) || isExportDeclaration(node)) {
        const typeOnly = isImportDeclaration(node)
            ? node.importClause?.phaseModifier === SyntaxKind.TypeKeyword
            : node.isTypeOnly;

        if (
            !typeOnly &&
            node.moduleSpecifier &&
            isStringLiteral(node.moduleSpecifier) &&
            isSourceFile(node.parent)
        ) {
            emit(node.moduleSpecifier);
        }
    } else if (isCallExpression(node) && node.expression.kind === SyntaxKind.ImportKeyword) {
        const [specifier] = node.arguments;

        if (specifier && isStringLiteralLikeNode(specifier)) emit(specifier);
    }

    node.forEachChild((child) => visitDirectImports(child, emit));
}

/**
 * Whether a file consists solely of import and export declarations.
 */
export function isFacadeModule(sourceFile: SourceFile): boolean {
    return sourceFile.statements.every(
        (statement) => isImportDeclaration(statement) || isExportDeclaration(statement),
    );
}
