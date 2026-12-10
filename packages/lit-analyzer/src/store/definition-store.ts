/**
 * @file Component analysis results, indexed by file and tag name.
 */

import {
    type AnalyzerResult,
    type ComponentDeclaration,
    type ComponentDefinition,
    visitAllHeritageClauses,
} from "@goauthentik/web-component-analyzer";

import type { SourceFile } from "typescript/ast";

function addToSetInMap<K, V>(map: Map<K, Set<V>>, key: K, value: V): void {
    let set = map.get(key);

    if (!set) {
        set = new Set();
        map.set(key, set);
    }

    set.add(value);
}

export class DefinitionStore {
    #resultForFile = new Map<string, AnalyzerResult>();
    #definitionForTagName = new Map<string, ComponentDefinition>();
    #intersectingDefinitionsForFile = new Map<string, Set<ComponentDefinition>>();

    public clear(): void {
        this.#resultForFile.clear();
        this.#definitionForTagName.clear();
        this.#intersectingDefinitionsForFile.clear();
    }

    public absorbAnalysisResult(sourceFile: SourceFile, result: AnalyzerResult): void {
        this.#resultForFile.set(sourceFile.fileName, result);

        for (const definition of result.componentDefinitions) {
            this.#definitionForTagName.set(definition.tagName, definition);

            const files = this.#intersectingDefinitionsForFile;

            addToSetInMap(files, definition.sourceFile.fileName, definition);

            const { declaration } = definition;

            if (!declaration) continue;

            addToSetInMap(files, declaration.sourceFile.fileName, definition);

            visitAllHeritageClauses(declaration, (clause) => {
                if (clause.declaration) {
                    addToSetInMap(files, clause.declaration.sourceFile.fileName, definition);
                }
            });
        }
    }

    public getAnalysisResultForFile(sourceFile: SourceFile): AnalyzerResult | undefined {
        return this.#resultForFile.get(sourceFile.fileName);
    }

    /**
     * Definitions whose tag name, declaration or any inherited declaration is in `sourceFile`.
     */
    public getDefinitionsWithDeclarationInFile(sourceFile: SourceFile): ComponentDefinition[] {
        return Array.from(this.#intersectingDefinitionsForFile.get(sourceFile.fileName) ?? []);
    }

    /**
     * Declarations, including inherited ones, that live in `sourceFile`.
     */
    public getComponentDeclarationsInFile(sourceFile: SourceFile): ComponentDeclaration[] {
        const declarations = new Set<ComponentDeclaration>();

        for (const definition of this.getDefinitionsWithDeclarationInFile(sourceFile)) {
            const { declaration } = definition;

            if (!declaration) continue;

            if (declaration.sourceFile.fileName === sourceFile.fileName) {
                declarations.add(declaration);
            }

            visitAllHeritageClauses(declaration, (clause) => {
                if (clause.declaration?.sourceFile.fileName === sourceFile.fileName) {
                    declarations.add(clause.declaration);
                }
            });
        }

        return Array.from(declarations);
    }

    public getDefinitionForTagName(tagName: string): ComponentDefinition | undefined {
        return this.#definitionForTagName.get(tagName);
    }

    public getDefinitionsInFile(sourceFile: SourceFile): ComponentDefinition[] {
        return this.#resultForFile.get(sourceFile.fileName)?.componentDefinitions ?? [];
    }
}
