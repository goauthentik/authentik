/**
 * @file Which custom elements each file imports, directly or transitively.
 */

import type { ComponentDefinition } from "@goauthentik/web-component-analyzer";

import type { SourceFile } from "typescript/ast";

export class DependencyStore {
    #importedTagNames = new Map<string, Set<string>>();

    public clear(): void {
        this.#importedTagNames.clear();
    }

    public absorbComponentDefinitionsForFile(
        sourceFile: SourceFile,
        definitions: readonly ComponentDefinition[],
    ): void {
        this.#importedTagNames.set(
            sourceFile.fileName,
            new Set(definitions.map((definition) => definition.tagName)),
        );
    }

    public hasTagNameBeenImported(fileName: string, tagName: string): boolean {
        return this.#importedTagNames.get(fileName)?.has(tagName) ?? false;
    }
}
