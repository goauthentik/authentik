/**
 * @file Feature discovery and refinement through flavors.
 */

import {
    type AnalyzerContext,
    type CachedFeatures,
    type DeclarationContext,
    emptyFeatures,
    type FeatureDiscoverMap,
    type FeatureTypeMap,
} from "#analyze/context";
import { mergeFeatures } from "#analyze/stages/merge";
import type {
    ComponentDeclaration,
    ComponentFeature,
    ComponentFeatureBase,
    ComponentFeatures,
} from "#model";

import type { Node } from "typescript/ast";

const COLLECTION_KEYS = {
    member: "members",
    method: "methods",
    event: "events",
    slot: "slots",
    cssproperty: "cssProperties",
    csspart: "cssParts",
} as const satisfies Record<ComponentFeature, keyof ComponentFeatures>;

/**
 * Run every flavor's refiner over a feature and push what survives into the collection.
 */
function refineFeature<K extends ComponentFeature>(
    kind: K,
    features: FeatureTypeMap[K][],
    context: AnalyzerContext | DeclarationContext,
    collection: ComponentFeatures,
): void {
    let refined: ComponentFeatureBase[] = features;

    if ("getDeclaration" in context) {
        const declaration = context.getDeclaration();

        for (const feature of refined) feature.declaration ??= declaration;
    }

    for (const flavor of context.flavors) {
        const refine = flavor.refineFeature?.[kind] as
            | ((feature: ComponentFeatureBase, context: AnalyzerContext) => unknown)
            | undefined;

        if (!refine) continue;

        refined = refined.flatMap((feature) => {
            const result = refine(feature, context) as
                | ComponentFeatureBase
                | ComponentFeatureBase[]
                | undefined;

            return result ?? [];
        });

        if (!refined.length) return;
    }

    (collection[COLLECTION_KEYS[kind]] as ComponentFeatureBase[]).push(...refined);
}

function visitFeatures<Context extends AnalyzerContext>(
    node: Node,
    context: Context,
    maps: readonly FeatureDiscoverMap<Context>[],
    collection: ComponentFeatures,
): void {
    for (const feature of context.config.features) {
        for (const map of maps) {
            const discover = map[feature] as
                | ((node: Node, context: Context) => FeatureTypeMap[typeof feature][] | undefined)
                | undefined;
            const found = discover?.(node, context);

            if (found) refineFeature(feature, found, context, collection);
        }
    }

    node.forEachChild((child) => visitFeatures(child, context, maps, collection));
}

/**
 * Features declared on (and inside) a declaration node.
 */
export function discoverFeatures(node: Node, context: DeclarationContext): ComponentFeatures {
    const owner = context.getDeclaration();
    const cached = context.cache.featureCollection.get(node);

    if (cached) {
        if (cached.owner !== owner) reassignOwner(cached, owner);

        return cached.features;
    }

    const collection = emptyFeatures();
    const maps = context.flavors.flatMap((flavor) =>
        flavor.discoverFeatures ? [flavor.discoverFeatures] : [],
    );

    visitFeatures(node, context, maps, collection);

    const merged = mergeFeatures(collection);

    context.cache.featureCollection.set(node, { owner, features: merged });

    return merged;
}

/**
 * Point features analyzed for a replaced declaration at its replacement.
 */
function reassignOwner(cached: CachedFeatures, owner: ComponentDeclaration): void {
    for (const key of Object.values(COLLECTION_KEYS)) {
        for (const feature of cached.features[key] as ComponentFeatureBase[]) {
            if (feature.declaration === cached.owner) feature.declaration = owner;
        }
    }

    cached.owner = owner;
}

/**
 * Features declared globally, such as on `HTMLElement` or `HTMLElementEventMap`.
 */
export function discoverGlobalFeatures(node: Node, context: AnalyzerContext): ComponentFeatures {
    const collection = emptyFeatures();
    const maps = context.flavors.flatMap((flavor) =>
        flavor.discoverGlobalFeatures ? [flavor.discoverGlobalFeatures] : [],
    );

    visitFeatures(node, context, maps, collection);

    return mergeFeatures(collection);
}
