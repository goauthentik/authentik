/**
 * @file The HTML node model produced from Lit templates.
 */

import type { LitHtmlAttributeModifier } from "#constants";
import type { HtmlDocument } from "#parse/document/html-document";
import type { Range } from "#types/range";

import type { Expression } from "typescript/ast";

export interface IHtmlNodeSourceCodeLocation extends Range {
    name: Range;
    startTag: Range;
    endTag?: Range;
}

export const HtmlNodeKind = {
    NODE: "NODE",
    SVG: "SVG",
    STYLE: "STYLE",
} as const;

export type HtmlNodeKind = (typeof HtmlNodeKind)[keyof typeof HtmlNodeKind];

export interface IHtmlNodeBase {
    tagName: string;
    location: IHtmlNodeSourceCodeLocation;
    attributes: HtmlNodeAttr[];
    parent?: HtmlNode;
    children: HtmlNode[];
    selfClosed: boolean;
    document: HtmlDocument;
}

export interface IHtmlNode extends IHtmlNodeBase {
    kind: typeof HtmlNodeKind.NODE;
}

export interface IHtmlNodeStyleTag extends IHtmlNodeBase {
    kind: typeof HtmlNodeKind.STYLE;
}

export interface IHtmlNodeSvgTag extends IHtmlNodeBase {
    kind: typeof HtmlNodeKind.SVG;
}

export type HtmlNode = IHtmlNode | IHtmlNodeStyleTag | IHtmlNodeSvgTag;

export function isHTMLNode(obj: object): obj is IHtmlNodeBase {
    return "tagName" in obj && "location" in obj && "attributes" in obj;
}

export const HtmlNodeAttrKind = {
    EVENT_LISTENER: "EVENT_LISTENER",
    ATTRIBUTE: "ATTRIBUTE",
    BOOLEAN_ATTRIBUTE: "BOOLEAN_ATTRIBUTE",
    PROPERTY: "PROPERTY",
} as const;

export type HtmlNodeAttrKind = (typeof HtmlNodeAttrKind)[keyof typeof HtmlNodeAttrKind];

export interface IHtmlNodeAttrSourceCodeLocation extends Range {
    name: Range;
}

export interface IHtmlNodeAttrBase {
    name: string;
    modifier?: LitHtmlAttributeModifier;
    location: IHtmlNodeAttrSourceCodeLocation;
    assignment?: HtmlNodeAttrAssignment;
    htmlNode: HtmlNode;
    document: HtmlDocument;
}

export interface IHtmlNodeAttrEventListener extends IHtmlNodeAttrBase {
    kind: typeof HtmlNodeAttrKind.EVENT_LISTENER;
    modifier: "@";
}

export interface IHtmlNodeAttrProp extends IHtmlNodeAttrBase {
    kind: typeof HtmlNodeAttrKind.PROPERTY;
    modifier: ".";
}

export interface IHtmlNodeBooleanAttribute extends IHtmlNodeAttrBase {
    kind: typeof HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE;
    modifier: "?";
}

export interface IHtmlNodeAttr extends IHtmlNodeAttrBase {
    kind: typeof HtmlNodeAttrKind.ATTRIBUTE;
    modifier: undefined;
}

export type HtmlNodeAttr =
    | IHtmlNodeAttrEventListener
    | IHtmlNodeAttrProp
    | IHtmlNodeAttr
    | IHtmlNodeBooleanAttribute;

export function isHTMLAttr(obj: object): obj is IHtmlNodeAttrBase {
    return "name" in obj && "location" in obj && "htmlNode" in obj;
}

export const HtmlNodeAttrAssignmentKind = {
    BOOLEAN: "BOOLEAN",
    EXPRESSION: "EXPRESSION",
    STRING: "STRING",
    MIXED: "MIXED",
    ELEMENT_EXPRESSION: "ELEMENT_EXPRESSION",
} as const;

export type HtmlNodeAttrAssignmentKind =
    (typeof HtmlNodeAttrAssignmentKind)[keyof typeof HtmlNodeAttrAssignmentKind];

export interface IHtmlNodeAttrAssignmentBase {
    location?: Range;
    htmlAttr: HtmlNodeAttr;
}

export interface IHtmlNodeAttrAssignmentExpression extends IHtmlNodeAttrAssignmentBase {
    kind: typeof HtmlNodeAttrAssignmentKind.EXPRESSION;
    location: Range;
    expression: Expression;
}

export interface IHtmlNodeAttrAssignmentElement extends IHtmlNodeAttrAssignmentBase {
    kind: typeof HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION;
    expression: Expression;
}

export interface IHtmlNodeAttrAssignmentString extends IHtmlNodeAttrAssignmentBase {
    kind: typeof HtmlNodeAttrAssignmentKind.STRING;
    location: Range;
    value: string;
}

export interface IHtmlNodeAttrAssignmentBoolean extends IHtmlNodeAttrAssignmentBase {
    kind: typeof HtmlNodeAttrAssignmentKind.BOOLEAN;
}

export interface IHtmlNodeAttrAssignmentMixed extends IHtmlNodeAttrAssignmentBase {
    kind: typeof HtmlNodeAttrAssignmentKind.MIXED;
    location: Range;
    values: (Expression | string)[];
}

export type HtmlNodeAttrAssignment =
    | IHtmlNodeAttrAssignmentBoolean
    | IHtmlNodeAttrAssignmentExpression
    | IHtmlNodeAttrAssignmentString
    | IHtmlNodeAttrAssignmentMixed
    | IHtmlNodeAttrAssignmentElement;
