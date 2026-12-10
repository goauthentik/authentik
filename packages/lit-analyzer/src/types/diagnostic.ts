/**
 * @file Diagnostics reported by rules, and the code-fix data they carry.
 */

import type { LitAnalyzerRuleId, LitDiagnosticSeverity } from "#config";
import type { HtmlNode, HtmlNodeAttr, HtmlNodeAttrAssignment } from "#types/html-node";
import type { SourceFileRange } from "#types/range";

import type { Identifier, SourceFile } from "typescript/ast";

export type RuleFixAction =
    | { kind: "changeTagName"; htmlNode: HtmlNode; newName: string }
    | { kind: "addAttribute"; htmlNode: HtmlNode; name: string; value?: string }
    | { kind: "changeAttributeName"; htmlAttr: HtmlNodeAttr; newName: string }
    | { kind: "changeAttributeModifier"; htmlAttr: HtmlNodeAttr; newModifier: string }
    | { kind: "changeAssignment"; assignment: HtmlNodeAttrAssignment; newValue: string }
    | { kind: "changeIdentifier"; identifier: Identifier; newText: string }
    | { kind: "import"; file: SourceFile; path: string; identifiers?: string[] }
    | { kind: "changeRange"; range: SourceFileRange; newText: string }
    | {
          kind: "extendGlobalDeclaration";
          file?: SourceFile;
          name: string;
          newMembers: string[];
      };

export type RuleFixActionKind = RuleFixAction["kind"];

export interface RuleFix {
    message: string;
    actions: RuleFixAction[];
}

export interface RuleDiagnostic {
    location: SourceFileRange;
    message: string;
    fixMessage?: string;
    suggestion?: string;
    /**
     * Code fixes, computed on demand. Not applied by this package yet.
     */
    fix?: () => RuleFix[] | RuleFix;
}

export interface LitDiagnostic {
    location: SourceFileRange;
    code?: number;
    message: string;
    fixMessage?: string;
    suggestion?: string;
    source: LitAnalyzerRuleId;
    severity: LitDiagnosticSeverity;
    file: SourceFile;
    fix?: RuleDiagnostic["fix"];
}
