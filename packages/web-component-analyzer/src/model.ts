/**
 * @file The analyzer's result model.
 */

import type { CallExpression, JSDoc, JSDocTag, Node, SourceFile } from "typescript/ast";
import type { Symbol, Type } from "typescript/sync";

//#region Types

/**
 * A type written as text (a JSDoc `@type`, a LitElement `type: Number`) rather
 * than inferred by the checker. The checker cannot build types from text, so
 * these are kept as data and compared structurally.
 */
export type HintType =
    | {
          kind:
              | "any"
              | "unknown"
              | "string"
              | "number"
              | "boolean"
              | "bigint"
              | "object"
              | "null"
              | "undefined";
      }
    | { kind: "literal"; value: string | number | boolean }
    | { kind: "array"; element: HintType }
    | { kind: "union"; types: readonly HintType[] };

export type MemberType = Type | HintType;

export function isHintType(type: MemberType): type is HintType {
    return typeof (type as HintType).kind === "string";
}

//#endregion

//#region JSDoc

export interface JsDocTagParsed {
    tag: string;
    name?: string;
    type?: string;
    optional?: boolean;
    default?: unknown;
    description?: string;
    className?: string;
    namespace?: string;
}

export interface JsDocTag {
    node?: JSDocTag;
    comment?: string;
    tag: string;
    parsed: () => JsDocTagParsed;
}

export interface JsDoc {
    node?: JSDoc;
    description?: string;
    tags?: JsDocTag[];
}

//#endregion

//#region Features

export type VisibilityKind = "public" | "protected" | "private";
export type ModifierKind = "readonly" | "static";
export type PriorityKind = "low" | "medium" | "high";

export type ComponentFeature = "member" | "method" | "cssproperty" | "csspart" | "event" | "slot";

export const ALL_COMPONENT_FEATURES: readonly ComponentFeature[] = [
    "member",
    "method",
    "cssproperty",
    "csspart",
    "event",
    "slot",
];

export interface ComponentFeatureBase {
    jsDoc?: JsDoc;
    declaration?: ComponentDeclaration;
}

export interface LitElementPropertyConfig {
    type?: HintType | string;
    attribute?: string | boolean;
    node?: {
        type?: Node;
        attribute?: Node;
        decorator?: CallExpression;
    };
    hasConverter?: boolean;
    default?: unknown;
    reflect?: boolean;
    state?: boolean;
}

export type ComponentMemberKind = "property" | "attribute";
export type ComponentMemberReflectKind = "to-attribute" | "to-property" | "both";

export interface ComponentMemberBase extends ComponentFeatureBase {
    kind: ComponentMemberKind;
    node: Node;
    priority?: PriorityKind;
    typeHint?: string;
    type: undefined | (() => MemberType);
    meta?: LitElementPropertyConfig;
    visibility?: VisibilityKind;
    reflect?: ComponentMemberReflectKind;
    required?: boolean;
    deprecated?: boolean | string;
    default?: unknown;
    modifiers?: Set<ModifierKind>;
}

export interface ComponentMemberProperty extends ComponentMemberBase {
    kind: "property";
    propName: string;
    attrName?: string;
}

export interface ComponentMemberAttribute extends ComponentMemberBase {
    kind: "attribute";
    attrName: string;
    propName?: undefined;
    modifiers?: undefined;
}

export type ComponentMember = ComponentMemberProperty | ComponentMemberAttribute;

export interface ComponentMethod extends ComponentFeatureBase {
    name: string;
    node?: Node;
    type?: () => MemberType;
    visibility?: VisibilityKind;
}

export interface ComponentEvent extends ComponentFeatureBase {
    name: string;
    node: Node;
    type?: () => MemberType;
    typeHint?: string;
    visibility?: VisibilityKind;
    deprecated?: boolean | string;
}

export interface ComponentSlot extends ComponentFeatureBase {
    name?: string;
    permittedTagNames?: string[];
}

export interface ComponentCssProperty extends ComponentFeatureBase {
    name: string;
    typeHint?: string;
    default?: unknown;
}

export interface ComponentCssPart extends ComponentFeatureBase {
    name: string;
}

export interface ComponentFeatures {
    members: ComponentMember[];
    methods: ComponentMethod[];
    events: ComponentEvent[];
    slots: ComponentSlot[];
    cssProperties: ComponentCssProperty[];
    cssParts: ComponentCssPart[];
}

//#endregion

//#region Declarations

export type ComponentHeritageClauseKind = "implements" | "extends" | "mixin";

export interface ComponentHeritageClause {
    kind: ComponentHeritageClauseKind;
    identifier: Node;
    declaration: ComponentDeclaration | undefined;
}

export type ComponentDeclarationKind = "mixin" | "interface" | "class";

export interface ComponentDeclaration extends ComponentFeatures {
    sourceFile: SourceFile;
    node: Node;
    declarationNodes: Set<Node>;
    kind: ComponentDeclarationKind;
    jsDoc?: JsDoc;
    symbol?: Symbol;
    deprecated?: boolean | string;
    heritageClauses: ComponentHeritageClause[];
}

export interface ComponentDefinition {
    sourceFile: SourceFile;
    identifierNodes: Set<Node>;
    tagNameNodes: Set<Node>;
    tagName: string;
    declaration?: ComponentDeclaration;
}

export interface AnalyzerResult {
    sourceFile: SourceFile;
    componentDefinitions: ComponentDefinition[];
    declarations?: ComponentDeclaration[];
    globalFeatures?: ComponentFeatures;
}

export interface AnalyzerConfig {
    analyzeDefaultLib?: boolean;
    analyzeDependencies?: boolean;
    analyzeGlobalFeatures?: boolean;
    analyzeAllDeclarations?: boolean;
    excludedDeclarationNames?: string[];
    features?: readonly ComponentFeature[];
}

//#endregion
