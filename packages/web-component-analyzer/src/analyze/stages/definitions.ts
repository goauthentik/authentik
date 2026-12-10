/**
 * @file Discovering custom element definitions (tag name to declaration).
 */

import {
    type AnalyzerContext,
    areDependenciesCurrent,
    areFilesCurrent,
    type CachedDefinitions,
    type DefinitionNodeResult,
    rememberDependencies,
} from "#analyze/context";
import type { ComponentDeclaration, ComponentDefinition } from "#model";
import { getSymbol, resolveSymbolDeclarations } from "#util/ast";
import { trackDependencies } from "#util/dependencies";

import type { Node, SourceFile } from "typescript/ast";
import type { Program } from "typescript/sync";

function visitDefinitions(
    node: Node,
    context: AnalyzerContext,
    emit: (results: readonly DefinitionNodeResult[]) => void,
): void {
    for (const flavor of context.flavors) {
        const discovery = flavor.discoverDefinitions?.(node, context);

        if (!discovery) continue;

        emit(discovery.definitions);

        if (!discovery.descend) return;

        break;
    }

    node.forEachChild((child) => visitDefinitions(child, context, emit));
}

/**
 * Definitions are unique by tag name; several definitions of one tag merge their declaration nodes.
 */
function collectDefinitions(sourceFile: SourceFile, context: AnalyzerContext): CachedDefinitions {
    const cached = context.cache.definitions.get(sourceFile);

    if (
        cached &&
        areFilesCurrent(cached.files, context.cache.root) &&
        areDependenciesCurrent(cached, context.cache.root)
    ) {
        return cached;
    }

    const { value, dependencies } = trackDependencies(() => buildDefinitions(sourceFile, context));

    rememberDependencies(context.cache.root, value, dependencies);

    return value;
}

function buildDefinitions(sourceFile: SourceFile, context: AnalyzerContext): CachedDefinitions {
    const byTagName = new Map<string, ComponentDefinition>();
    const declarationNodes = new Map<ComponentDefinition, Set<Node>>();

    visitDefinitions(sourceFile, context, (results) => {
        for (const result of results) {
            let definition = byTagName.get(result.tagName);

            if (!definition) {
                definition = {
                    sourceFile,
                    tagName: result.tagName,
                    tagNameNodes: new Set(),
                    identifierNodes: new Set(),
                };
                byTagName.set(result.tagName, definition);
            }

            if (result.identifierNode) definition.identifierNodes.add(result.identifierNode);
            if (result.tagNameNode) definition.tagNameNodes.add(result.tagNameNode);

            let nodes = declarationNodes.get(definition);

            if (!nodes) {
                nodes = new Set();
                declarationNodes.set(definition, nodes);
            }

            const symbol = result.identifierNode
                ? getSymbol(result.identifierNode, context)
                : undefined;
            const declarations = symbol
                ? resolveSymbolDeclarations(symbol)
                : result.declarationNode
                  ? [result.declarationNode]
                  : [];

            for (const declaration of declarations) nodes.add(declaration);
        }
    });

    // Drop unnamed definitions whose declaration is also defined under a tag name.
    for (const [definition, nodes] of declarationNodes) {
        if (definition.tagName !== "") continue;

        for (const [other, otherNodes] of declarationNodes) {
            if (other !== definition && [...nodes].some((node) => otherNodes.has(node))) {
                declarationNodes.delete(definition);
                break;
            }
        }
    }

    const files = new Set([sourceFile]);

    for (const nodes of declarationNodes.values()) {
        for (const node of nodes) files.add(node.getSourceFile());
    }

    const result = { definitions: declarationNodes, files };

    context.cache.definitions.set(sourceFile, result);

    return result;
}

/**
 * Definitions in a source file. Each declaration is analyzed on first access per program.
 */
export function discoverDefinitions(
    sourceFile: SourceFile,
    context: AnalyzerContext,
    analyzeDeclaration: (nodes: Node[]) => ComponentDeclaration | undefined,
): ComponentDefinition[] {
    const { root } = context.cache;
    const cached = collectDefinitions(sourceFile, context);
    const { definitions, files } = cached;

    return (cached.results ??= [...definitions].map(([definition, nodes]) => {
        let memo:
            | { program: Program | undefined; declaration: ComponentDeclaration | undefined }
            | undefined;

        return {
            ...definition,
            get declaration() {
                if (memo?.program !== root.program) {
                    memo = {
                        program: root.program,
                        // Nodes from a replaced file must not reach the current checker.
                        declaration: areFilesCurrent(files, root)
                            ? analyzeDeclaration([...nodes])
                            : undefined,
                    };
                }

                return memo!.declaration;
            },
        };
    }));
}
