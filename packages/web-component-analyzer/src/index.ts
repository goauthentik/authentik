/**
 * @file Public entry point.
 */

export {
    analyzeHTMLElement,
    analyzeSourceFile,
    analyzeText,
    DEFAULT_FLAVORS,
    type AnalyzerOptions,
    type AnalyzeTextOptions,
    type AnalyzeTextResult,
    type VirtualSourceFile,
} from "#analyze/analyze";
export { createAnalyzerCache } from "#analyze/context";
export type {
    AnalyzerCache,
    AnalyzerContext,
    AnalyzerFlavor,
    DeclarationContext,
    DefinitionDiscovery,
    DefinitionNodeResult,
    FeatureDiscoverMap,
    FeatureRefineMap,
    FeatureTypeMap,
    InheritanceResult,
} from "#analyze/context";
export { customElementFlavor } from "#flavors/custom-element/index";
export { jsDocFlavor } from "#flavors/js-doc/index";
export { litElementFlavor } from "#flavors/lit-element/index";
export { AnalyzerSession, type AnalyzerSessionInit } from "#host/session";
export * from "#model";
export {
    getExtendsHeritageClauses,
    getExtendsHeritageClausesInChain,
    getMixinHeritageClauses,
    getMixinHeritageClausesInChain,
    getSuperclassHeritageClause,
    visitAllHeritageClauses,
} from "#util/component-declaration";
export { getJsDoc, parseJsDocTagString } from "#util/js-doc";
export { parseJsDocTypeExpression } from "#util/type";
