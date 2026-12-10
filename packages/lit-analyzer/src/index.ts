/**
 * @file Public entry point.
 */

export * from "#analyzer";
export * from "#config";
export { PLUGIN_NAMES, readPluginConfig } from "#cli/tsconfig-plugin";
export * from "#constants";
export * from "#data/built-in-html-collection";
export * from "#data/user-config-html-collection";
export * from "#parse/html-data/convert-component-definitions";
export { ALL_RULES } from "#rules/all-rules";
export type * from "#rules/rule";
export { RuleCollection, type ReportedRuleDiagnostic } from "#rules/rule-collection";
export * from "#store/definition-store";
export * from "#store/dependency-store";
export * from "#store/html-store";
export type * from "#types/diagnostic";
export * from "#types/language";
export * from "#typing/assignability";
export * from "#parse/dependencies/parse-dependencies";
export {
    isFacadeModule,
    type VisitDependenciesContext,
    visitIndirectImportsFromSourceFile,
} from "#parse/dependencies/visit-dependencies";
export * from "#parse/document/html-document";
export * from "#parse/document/parse-documents-in-source-file";
export * from "#parse/document/parse-html-document";
export * from "#parse/document/text-document";
export * from "#parse/document/virtual-document";
export * from "#parse/html-data/html-tag";
export * from "#parse/html-data/parse-vscode-html-data";
export * from "#parse/tagged-template/find-tagged-templates";
export * from "#types/html-node";
export type * from "#types/range";
export * from "#util/lit-attr-name";
export * from "#util/range";
