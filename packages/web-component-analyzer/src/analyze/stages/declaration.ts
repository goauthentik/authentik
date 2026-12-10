/**
 * @file Building a component declaration: inheritance, features, merging, refinement.
 */

import {
    type AnalyzerCache,
    type AnalyzerContext,
    areDependenciesCurrent,
    areFilesCurrent,
    type DeclarationContext,
    rememberDependencies,
} from "#analyze/context";
import { discoverFeatures } from "#analyze/stages/features";
import { mergeFeatures } from "#analyze/stages/merge";
import type {
    ComponentDeclaration,
    ComponentDeclarationKind,
    ComponentFeatures,
    ComponentHeritageClause,
} from "#model";
import { getNodeName, getSymbol, resolveDeclarations, resolveSymbolDeclarations } from "#util/ast";
import { lazyChecked } from "#util/checker";
import { recordDependencies, trackDependencies } from "#util/dependencies";
import { getJsDoc } from "#util/js-doc";

import type { Node, SourceFile } from "typescript/ast";
import { isClassDeclaration } from "typescript/ast/is";

export function shouldExcludeNode(node: Node, context: AnalyzerContext): boolean {
    if (context.flavors.some((flavor) => flavor.excludeNode?.(node, context))) return true;

    const name = getNodeName(node);

    return name !== undefined && context.config.excludedDeclarationNames.includes(name);
}

function discoverInheritance(
    nodes: readonly Node[],
    visitedNodes: Set<Node>,
    context: AnalyzerContext,
): {
    declarationKind: ComponentDeclarationKind;
    declarationNodes: Node[];
    heritageClauses: ComponentHeritageClause[];
} {
    let declarationKind: ComponentDeclarationKind | undefined;
    const heritageClauses: ComponentHeritageClause[] = [];
    const declarationNodes = new Set<Node>();

    for (const node of nodes) {
        visitedNodes.add(node);

        for (const flavor of context.flavors) {
            const result = flavor.discoverInheritance?.(node, context);

            if (!result) continue;

            declarationKind ??= result.declarationKind;
            for (const declaration of result.declarationNodes ?? [])
                declarationNodes.add(declaration);
            heritageClauses.push(...(result.heritageClauses ?? []));
        }
    }

    return {
        declarationKind: declarationKind ?? "class",
        declarationNodes: [...declarationNodes],
        heritageClauses,
    };
}

/**
 * Analyze the declaration made of the given nodes; the first is the main one.
 */
export function analyzeComponentDeclaration(
    initialNodes: readonly Node[],
    context: AnalyzerContext,
    visitedNodes = new Set<Node>(),
): ComponentDeclaration | undefined {
    const [mainNode] = initialNodes;

    if (!mainNode) return undefined;

    const { root } = context.cache;
    const cached = context.cache.componentDeclaration.get(mainNode);

    if (cached && isDeclarationCurrent(cached, root)) {
        const dependencies = root.dependencies.get(cached);

        if (dependencies) recordDependencies(dependencies);

        return cached;
    }

    const { value, dependencies } = trackDependencies(() =>
        buildComponentDeclaration(initialNodes, mainNode, context, visitedNodes),
    );

    if (value) rememberDependencies(root, value, dependencies);

    return value;
}

function buildComponentDeclaration(
    initialNodes: readonly Node[],
    mainNode: Node,
    context: AnalyzerContext,
    visitedNodes: Set<Node>,
): ComponentDeclaration | undefined {
    const { declarationKind, declarationNodes, heritageClauses } = discoverInheritance(
        initialNodes,
        visitedNodes,
        context,
    );

    for (const clause of heritageClauses) {
        const declarations = resolveDeclarations(clause.identifier, context).filter(
            (node) => !visitedNodes.has(node) && !shouldExcludeNode(node, context),
        );

        if (declarations.length) {
            clause.declaration = analyzeComponentDeclaration(declarations, context, visitedNodes);
        }
    }

    const sourceFile = mainNode.getSourceFile();
    const declaration: ComponentDeclaration = {
        sourceFile,
        node: mainNode,
        declarationNodes: new Set(declarationNodes),
        heritageClauses,
        kind: declarationKind,
        events: [],
        cssParts: [],
        cssProperties: [],
        members: [],
        methods: [],
        slots: [],
        jsDoc: getJsDoc(mainNode),
    };

    const declarationContext: DeclarationContext = {
        ...context,
        declarationNode: mainNode,
        sourceFile,
        getDeclaration: () => declaration,
    };

    const collections: ComponentFeatures[] = [];

    for (const node of declarationNodes) {
        if (shouldExcludeNode(node, context)) continue;

        collections.push(
            discoverFeatures(node, {
                ...declarationContext,
                declarationNode: node,
                sourceFile: node.getSourceFile(),
            }),
        );
    }

    for (const clause of heritageClauses) {
        if (clause.declaration) collections.push(clause.declaration);
    }

    if (!collections.length) return finishDeclaration(declaration, mainNode, context);

    let refined: ComponentDeclaration = {
        ...declaration,
        ...pickFeatures(mergeFeatures(collections)),
    };

    for (const flavor of context.flavors) {
        refined = flavor.refineDeclaration?.(refined, declarationContext) ?? refined;
    }

    Object.assign(declaration, refined);
    context.cache.componentDeclaration.set(mainNode, declaration);

    return finishDeclaration(declaration, mainNode, context);
}

function finishDeclaration(
    declaration: ComponentDeclaration,
    mainNode: Node,
    context: AnalyzerContext,
): ComponentDeclaration {
    const { root } = context.cache;
    const symbol = lazyChecked(context.checker, () =>
        // A replaced declaration's node must not reach the current checker.
        areFilesCurrent([declaration.sourceFile], root) ? getSymbol(mainNode, context) : undefined,
    );

    Object.defineProperty(declaration, "symbol", { get: symbol, configurable: true });

    if (context.cache.root.program) {
        context.cache.root.confirmed.set(declaration, context.cache.root.program);
    }

    return declaration;
}

/**
 * A cached declaration holds while every file it and its heritage chain were read from is
 * unchanged.
 */
function isDeclarationCurrent(declaration: ComponentDeclaration, cache: AnalyzerCache): boolean {
    const { program } = cache;

    if (!program) return false;
    if (cache.confirmed.get(declaration) === program) return true;

    const files = new Set([declaration.sourceFile]);

    for (const node of declaration.declarationNodes) files.add(node.getSourceFile());

    const current =
        areFilesCurrent(files, cache) &&
        areDependenciesCurrent(declaration, cache) &&
        declaration.heritageClauses.every(
            (clause) =>
                areFilesCurrent([clause.identifier.getSourceFile()], cache) &&
                (!clause.declaration || isDeclarationCurrent(clause.declaration, cache)),
        );

    if (current) cache.confirmed.set(declaration, program);

    return current;
}

function pickFeatures({
    members,
    methods,
    events,
    slots,
    cssProperties,
    cssParts,
}: ComponentFeatures): ComponentFeatures {
    return { members, methods, events, slots, cssProperties, cssParts };
}

/**
 * Analyze every exported class in a source file.
 */
export function discoverDeclarations(
    sourceFile: SourceFile,
    context: AnalyzerContext,
): ComponentDeclaration[] {
    const moduleSymbol = context.checker.getSymbolAtLocation(sourceFile);

    if (!moduleSymbol) return [];

    const declarations: ComponentDeclaration[] = [];

    for (const symbol of context.checker.getExportsOfModule(moduleSymbol)) {
        const node = symbol.valueDeclaration?.resolve();

        if (!node || !isClassDeclaration(node)) continue;

        const declaration = analyzeComponentDeclaration(resolveSymbolDeclarations(symbol), context);

        if (declaration) declarations.push(declaration);
    }

    return declarations;
}
