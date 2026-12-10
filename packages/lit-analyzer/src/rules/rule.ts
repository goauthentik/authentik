/**
 * @file The rule module contract.
 */

import type { LitAnalyzerConfig, LitAnalyzerRuleId } from "#config";
import type { DefinitionStore } from "#store/definition-store";
import type { DependencyStore } from "#store/dependency-store";
import type { HtmlStore } from "#store/html-store";
import type { RuleDiagnostic } from "#types/diagnostic";
import type { HtmlNode, HtmlNodeAttr, HtmlNodeAttrAssignment } from "#types/html-node";

import type {
    ComponentDeclaration,
    ComponentDefinition,
    ComponentMember,
} from "@goauthentik/web-component-analyzer";

import type { SourceFile } from "typescript/ast";
import type { Checker, Program } from "typescript/sync";

export interface RuleModuleContext {
    readonly program: Program;
    readonly checker: Checker;
    readonly file: SourceFile;

    readonly htmlStore: HtmlStore;
    readonly dependencyStore: DependencyStore;
    readonly definitionStore: DefinitionStore;

    readonly config: LitAnalyzerConfig;

    /**
     * Reports a diagnostic and stops lower-priority rules for the current item.
     */
    report(diagnostic: RuleDiagnostic): void;
    /**
     * Stops lower-priority rules for the current item without reporting.
     */
    break(): void;
}

export type RuleModulePriority = "low" | "medium" | "high";

export interface RuleModuleImplementation {
    visitHtmlNode?(node: HtmlNode, context: RuleModuleContext): void;
    visitHtmlAttribute?(attribute: HtmlNodeAttr, context: RuleModuleContext): void;
    visitHtmlAssignment?(assignment: HtmlNodeAttrAssignment, context: RuleModuleContext): void;

    visitComponentDefinition?(definition: ComponentDefinition, context: RuleModuleContext): void;
    visitComponentDeclaration?(declaration: ComponentDeclaration, context: RuleModuleContext): void;
    visitComponentMember?(member: ComponentMember, context: RuleModuleContext): void;
}

export interface RuleModule extends RuleModuleImplementation {
    id: LitAnalyzerRuleId;
    meta?: { priority?: RuleModulePriority };
}
