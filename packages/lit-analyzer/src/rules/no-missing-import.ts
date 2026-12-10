/**
 * @file Requires custom elements used in a template to be imported by its file.
 */

import { basename, dirname, posix } from "node:path";

import { parseAllIndirectImports } from "#parse/dependencies/parse-dependencies";
import type { RuleModule } from "#rules/rule";
import { isCustomElementTagName } from "#util/is-valid-name";
import { rangeFromHtmlNode } from "#util/range";

import type { SourceFile } from "typescript/ast";
import type { Program } from "typescript/sync";

/**
 * A relative module specifier from one file to another.
 */
export function getRelativePathForImport(fromFileName: string, toFileName: string): string {
    const path = posix.relative(dirname(fromFileName), dirname(toFileName));
    const withoutExtension = basename(toFileName).replace(/\.[^/.]+$/, "");
    const prefix = path.startsWith("../") ? "" : "./";

    return `${prefix}${path ? `${path}/` : ""}${withoutExtension}`
        .replace(/^.*node_modules\//, "")
        .replace(/\.d$/, "")
        .replace(/\/index$/, "");
}

interface DefiningFileImports {
    program: Program;
    files: Set<SourceFile>;
    fileNames: Set<string>;
}

const importsByDefiningFile = new WeakMap<SourceFile, DefiningFileImports>();

/**
 * Whether the module defining an element imports `fileName`, as when a barrel
 * defines a tag rendered by its own implementation module.
 */
function isImportedByDefiningFile(
    program: Program,
    definingFile: SourceFile,
    fileName: string,
): boolean {
    let imported = importsByDefiningFile.get(definingFile);

    if (imported && imported.program !== program) {
        // A file with a known name but a new identity has changed.
        const stale = [...imported.files].some(
            (file) => program.getSourceFile(file.fileName) !== file,
        );

        imported = stale ? undefined : { ...imported, program };
    }

    if (!imported) {
        const files = parseAllIndirectImports(definingFile, { program, maxExternalDepth: 0 });

        imported = { program, files, fileNames: new Set([...files].map((file) => file.fileName)) };
    }

    importsByDefiningFile.set(definingFile, imported);

    return imported.fileNames.has(fileName);
}

const rule: RuleModule = {
    id: "no-missing-import",
    meta: { priority: "low" },
    visitHtmlNode(htmlNode, context) {
        const { htmlStore, config, definitionStore, dependencyStore, file } = context;

        if (!htmlStore.getHtmlTag(htmlNode)) return;
        if (!isCustomElementTagName(htmlNode.tagName)) return;

        // Without a definition there is nothing to import.
        const definition = definitionStore.getDefinitionForTagName(htmlNode.tagName);

        if (!definition) return;
        if (dependencyStore.hasTagNameBeenImported(file.fileName, htmlNode.tagName)) return;
        if (isImportedByDefiningFile(context.program, definition.sourceFile, file.fileName)) return;

        context.report({
            location: rangeFromHtmlNode(htmlNode),
            message: `Missing import for <${htmlNode.tagName}>`,
            suggestion: config.dontSuggestConfigChanges
                ? undefined
                : `You can disable this check by disabling the 'no-missing-import' rule.`,
            fix: () => {
                const path = getRelativePathForImport(
                    file.fileName,
                    definition.sourceFile.fileName,
                );

                return {
                    message: `Import <${definition.tagName}> from module "${path}"`,
                    actions: [{ kind: "import", path, file }],
                };
            },
        });
    },
};

export default rule;
