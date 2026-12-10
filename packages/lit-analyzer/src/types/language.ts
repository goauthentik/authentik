/**
 * @file Editor feature results: completions, quick info, definitions, renames and outlining.
 */

import type { SourceFileRange } from "#types/range";

export type LitTargetKind =
    | "memberFunctionElement"
    | "functionElement"
    | "constructorImplementationElement"
    | "variableElement"
    | "classElement"
    | "interfaceElement"
    | "moduleElement"
    | "memberVariableElement"
    | "constElement"
    | "enumElement"
    | "keyword"
    | "alias"
    | "member"
    | "label"
    | "unknown";

export interface LitCompletion {
    /**
     * Label shown in the list.
     */
    name: string;
    kind: LitTargetKind;
    kindModifiers?: "color";
    /**
     * Text replacing {@linkcode LitCompletion.range}, or inserted at the position without one.
     */
    insert: string;
    /**
     * Whether {@linkcode LitCompletion.insert} uses snippet syntax.
     */
    snippet?: boolean;
    range?: SourceFileRange;
    importance?: "high" | "medium" | "low";
    sortText?: string;
    /**
     * Markdown documentation, computed on demand.
     */
    documentation?(): string | undefined;
}

export interface LitCompletionDetails {
    name: string;
    kind: LitTargetKind;
    primaryInfo: string;
}

export interface LitQuickInfo {
    range: SourceFileRange;
    /**
     * Signature-like summary, shown as code.
     */
    primaryInfo: string;
    /**
     * Markdown description.
     */
    secondaryInfo?: string;
}

export interface LitDefinitionTarget {
    fileName: string;
    range: SourceFileRange;
    name?: string;
}

export interface LitDefinition {
    fromRange: SourceFileRange;
    targets: LitDefinitionTarget[];
}

export interface LitRenameInfo {
    kind: LitTargetKind;
    displayName: string;
    fullDisplayName: string;
    range: SourceFileRange;
}

export interface LitRenameLocation {
    fileName: string;
    range: SourceFileRange;
}

export interface LitClosingTagInfo {
    newText: string;
}

export const LitOutliningSpanKind = {
    Comment: "comment",
    Region: "region",
    Code: "code",
    Imports: "imports",
} as const;

export type LitOutliningSpanKind = (typeof LitOutliningSpanKind)[keyof typeof LitOutliningSpanKind];

export interface LitOutliningSpan {
    location: SourceFileRange;
    bannerText: string;
    autoCollapse?: boolean;
    kind: LitOutliningSpanKind;
}
