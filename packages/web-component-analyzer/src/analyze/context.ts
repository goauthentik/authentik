/**
 * @file The context threaded through every stage, and the flavor contract.
 */

import {
    ALL_COMPONENT_FEATURES,
    type AnalyzerConfig,
    type ComponentCssPart,
    type ComponentCssProperty,
    type ComponentDeclaration,
    type ComponentDeclarationKind,
    type ComponentDefinition,
    type ComponentEvent,
    type ComponentFeature,
    type ComponentFeatures,
    type ComponentHeritageClause,
    type ComponentMember,
    type ComponentMethod,
    type ComponentSlot,
} from "#model";
import { createCheckerView, unwrapChecker } from "#util/checker";
import type { Dependencies } from "#util/dependencies";

import type { Node, SourceFile } from "typescript/ast";
import type { Checker, Program } from "typescript/sync";

export interface FeatureTypeMap {
    member: ComponentMember;
    method: ComponentMethod;
    cssproperty: ComponentCssProperty;
    csspart: ComponentCssPart;
    event: ComponentEvent;
    slot: ComponentSlot;
}

/**
 * Caches for one flavor set and config.
 */
export interface ScopedAnalyzerCache {
    featureCollection: WeakMap<Node, CachedFeatures>;
    componentDeclaration: WeakMap<Node, ComponentDeclaration>;
    definitions: WeakMap<SourceFile, CachedDefinitions>;
    globalFeatures: WeakMap<SourceFile, ComponentFeatures>;
    /**
     * Cleared whenever the program changes.
     */
    general: Map<string, unknown>;
    root: AnalyzerCache;
}

export interface CachedFeatures {
    /**
     * The declaration the features were discovered for.
     */
    owner: ComponentDeclaration;
    features: ComponentFeatures;
}

export interface CachedDefinitions {
    definitions: Map<ComponentDefinition, Set<Node>>;
    files: Set<SourceFile>;
    /**
     * Definitions handed out for these nodes, reused while the files are current.
     */
    results?: ComponentDefinition[];
}

/**
 * Analysis reusable across programs. Cached data must hold nodes, not checker objects.
 */
export interface AnalyzerCache {
    program: Program | undefined;
    checker: Checker | undefined;
    /**
     * Forwards to `checker`, so values read through it later use the current checker.
     */
    readonly checkerView: Checker;
    readonly scopes: Map<string, ScopedAnalyzerCache>;
    /**
     * The program each cached declaration was last confirmed current for.
     */
    readonly confirmed: WeakMap<ComponentDeclaration, Program>;
    /**
     * Files each cached entry read nodes from.
     */
    readonly dependencies: WeakMap<object, Dependencies>;
    /**
     * The program's file names, joined; computed once per program.
     */
    fileList?: { program: Program; key: string };
}

export function createAnalyzerCache(): AnalyzerCache {
    const cache: AnalyzerCache = {
        program: undefined,
        checker: undefined,
        checkerView: createCheckerView(() => {
            if (!cache.checker) throw new Error("AnalyzerCache has no checker yet");

            return cache.checker;
        }),
        scopes: new Map(),
        confirmed: new WeakMap(),
        dependencies: new WeakMap(),
    };

    return cache;
}

/**
 * Point the cache at a program and its checker.
 */
export function bindAnalyzerCache(cache: AnalyzerCache, program: Program, checker: Checker): void {
    if (cache.program === program && cache.checker === checker) return;

    cache.program = program;
    cache.checker = unwrapChecker(checker);

    for (const scope of cache.scopes.values()) scope.general.clear();
}

/**
 * Whether every file `files` holds is unchanged in the cache's current program.
 */
function fileListKey(cache: AnalyzerCache, program: Program): string {
    if (cache.fileList?.program !== program) {
        cache.fileList = { program, key: program.getSourceFileNames().join("\n") };
    }

    return cache.fileList.key;
}

/**
 * Stores what an entry depended on, with the file list it was computed against.
 */
export function rememberDependencies(
    cache: AnalyzerCache,
    entry: object,
    dependencies: Dependencies,
): void {
    if (cache.program && dependencies.unresolved) {
        dependencies.fileListKey = fileListKey(cache, cache.program);
    }

    cache.dependencies.set(entry, dependencies);
}

/**
 * Whether every file an entry read is unchanged and, if a reference failed to
 * resolve, no file was added or removed since.
 */
export function areDependenciesCurrent(entry: object, cache: AnalyzerCache): boolean {
    const dependencies = cache.dependencies.get(entry);

    if (!dependencies || !cache.program) return true;
    if (!areFilesCurrent(dependencies.files, cache)) return false;

    return (
        !dependencies.unresolved || dependencies.fileListKey === fileListKey(cache, cache.program)
    );
}

export function areFilesCurrent(files: Iterable<SourceFile>, cache: AnalyzerCache): boolean {
    const { program } = cache;

    if (!program) return false;

    for (const file of files) {
        if (program.getSourceFile(file.fileName) !== file) return false;
    }

    return true;
}

export interface AnalyzerContext {
    program: Program;
    checker: Checker;
    config: Required<
        Pick<
            AnalyzerConfig,
            "analyzeDefaultLib" | "analyzeDependencies" | "excludedDeclarationNames" | "features"
        >
    > &
        AnalyzerConfig;
    flavors: readonly AnalyzerFlavor[];
    cache: ScopedAnalyzerCache;
}

export interface DeclarationContext extends AnalyzerContext {
    declarationNode: Node;
    sourceFile: SourceFile;
    getDeclaration: () => ComponentDeclaration;
}

export interface DefinitionNodeResult {
    tagName: string;
    /**
     * The node holding the tag name.
     */
    tagNameNode?: Node;
    /**
     * A node referring to the declaration.
     */
    identifierNode?: Node;
    /**
     * The declaration itself, when there is no identifier to resolve.
     */
    declarationNode?: Node;
}

export interface DefinitionDiscovery {
    definitions: DefinitionNodeResult[];
    /**
     * Keep visiting the children of the matched node.
     */
    descend?: boolean;
}

export interface InheritanceResult {
    heritageClauses?: ComponentHeritageClause[];
    declarationNodes?: Node[];
    declarationKind?: ComponentDeclarationKind;
}

export type FeatureDiscoverMap<Context extends AnalyzerContext> = {
    [K in ComponentFeature]?: (node: Node, context: Context) => FeatureTypeMap[K][] | undefined;
};

export type FeatureRefineMap = {
    [K in ComponentFeature]?: (
        feature: FeatureTypeMap[K],
        context: AnalyzerContext,
    ) => FeatureTypeMap[K] | FeatureTypeMap[K][] | undefined;
};

export interface AnalyzerFlavor {
    readonly name: string;
    excludeNode?(node: Node, context: AnalyzerContext): boolean | undefined;
    discoverDefinitions?(node: Node, context: AnalyzerContext): DefinitionDiscovery | undefined;
    discoverInheritance?(node: Node, context: AnalyzerContext): InheritanceResult | undefined;
    discoverFeatures?: FeatureDiscoverMap<DeclarationContext>;
    discoverGlobalFeatures?: FeatureDiscoverMap<AnalyzerContext>;
    refineFeature?: FeatureRefineMap;
    refineDeclaration?(
        declaration: ComponentDeclaration,
        context: DeclarationContext,
    ): ComponentDeclaration | undefined;
}

export function emptyFeatures(): ComponentFeatures {
    return { members: [], methods: [], events: [], slots: [], cssProperties: [], cssParts: [] };
}

const defaultCaches = new WeakMap<Program, AnalyzerCache>();

function getScope(cache: AnalyzerCache, key: string): ScopedAnalyzerCache {
    let scope = cache.scopes.get(key);

    if (!scope) {
        scope = {
            featureCollection: new WeakMap(),
            componentDeclaration: new WeakMap(),
            definitions: new WeakMap(),
            globalFeatures: new WeakMap(),
            general: new Map(),
            root: cache,
        };
        cache.scopes.set(key, scope);
    }

    return scope;
}

export interface ContextInit {
    program: Program;
    checker: Checker;
    flavors: readonly AnalyzerFlavor[];
    config?: AnalyzerConfig;
    /**
     * Defaults to a cache that lives as long as the program.
     */
    cache?: AnalyzerCache;
}

export function createContext({
    program,
    checker,
    flavors,
    config = {},
    cache,
}: ContextInit): AnalyzerContext {
    const resolved = {
        ...config,
        analyzeDefaultLib: config.analyzeDefaultLib ?? false,
        analyzeDependencies: config.analyzeDependencies ?? false,
        excludedDeclarationNames: config.excludedDeclarationNames ?? [],
        features: config.features ?? ALL_COMPONENT_FEATURES,
    };
    const key = JSON.stringify([
        flavors.map((flavor) => flavor.name),
        resolved.analyzeDefaultLib,
        resolved.analyzeDependencies,
        resolved.excludedDeclarationNames,
        resolved.features,
    ]);

    if (!cache) {
        cache = defaultCaches.get(program) ?? createAnalyzerCache();
        defaultCaches.set(program, cache);
    }

    bindAnalyzerCache(cache, program, checker);

    return {
        program,
        checker: cache.checkerView,
        flavors,
        config: resolved,
        cache: getScope(cache, key),
    };
}
