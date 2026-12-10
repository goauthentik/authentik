/**
 * @file Parses an html`...` template into the {@linkcode HtmlNode} model via parse5.
 */

import {
    LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER,
    LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
    LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
    TS_IGNORE_FLAG,
} from "#constants";
import { HtmlDocument } from "#parse/document/html-document";
import { VirtualAstHtmlDocument, type VirtualDocumentPart } from "#parse/document/virtual-document";
import {
    type HtmlNode,
    type HtmlNodeAttr,
    type HtmlNodeAttrAssignment,
    HtmlNodeAttrAssignmentKind,
    HtmlNodeAttrKind,
    type IHtmlNodeAttrBase,
    type IHtmlNodeAttrSourceCodeLocation,
    type IHtmlNodeBase,
    type IHtmlNodeSourceCodeLocation,
    HtmlNodeKind,
} from "#types/html-node";
import type { Range } from "#types/range";
import { parseLitAttrName } from "#util/lit-attr-name";
import { makeDocumentRange } from "#util/range";

import { type DefaultTreeAdapterMap, defaultTreeAdapter, parseFragment } from "parse5";
import type { Expression, TaggedTemplateExpression } from "typescript/ast";

type P5ChildNode = DefaultTreeAdapterMap["childNode"];
type P5Element = DefaultTreeAdapterMap["element"];
type P5Attribute = P5Element["attrs"][number];
type P5ElementLocation = NonNullable<P5Element["sourceCodeLocation"]>;
type P5Location = NonNullable<P5ElementLocation["startTag"]>;

/**
 * An element with the location info parse5 omits for implied elements.
 */
interface LocatedElement extends P5Element {
    sourceCodeLocation: P5ElementLocation & { startTag: P5Location };
}

interface ParseHtmlContext {
    html: string;
    document: HtmlDocument;
    getPartsAtOffsetRange(range: Range): VirtualDocumentPart[];
}

export function parseHtmlDocuments(nodes: readonly TaggedTemplateExpression[]): HtmlDocument[] {
    return nodes.map(parseHtmlDocument);
}

export function parseHtmlDocument(node: TaggedTemplateExpression): HtmlDocument {
    const virtualDocument = new VirtualAstHtmlDocument(node);
    const html = virtualDocument.text;
    const fragment = parseFragment(html, { sourceCodeLocationInfo: true });
    const document = new HtmlDocument(virtualDocument, []);

    const context: ParseHtmlContext = {
        html,
        document,
        getPartsAtOffsetRange: (range) =>
            virtualDocument.getPartsAtDocumentRange(makeDocumentRange(range)),
    };

    document.rootNodes = parseHtmlNodes(fragment.childNodes, undefined, context);

    return document;
}

function isLocatedElement(node: P5ChildNode): node is LocatedElement {
    return defaultTreeAdapter.isElementNode(node) && !!node.sourceCodeLocation?.startTag;
}

function parseHtmlNodes(
    p5Nodes: readonly P5ChildNode[],
    parent: HtmlNode | undefined,
    context: ParseHtmlContext,
): HtmlNode[] {
    const htmlNodes: HtmlNode[] = [];
    let ignoreNextNode = false;

    for (const p5Node of p5Nodes) {
        if (defaultTreeAdapter.isCommentNode(p5Node) && p5Node.data.includes(TS_IGNORE_FLAG)) {
            ignoreNextNode = true;
        }

        if (!defaultTreeAdapter.isElementNode(p5Node)) continue;

        if (ignoreNextNode) {
            ignoreNextNode = false;
            continue;
        }

        // Elements implied by the parser have no location and are skipped.
        if (!isLocatedElement(p5Node)) continue;

        htmlNodes.push(parseHtmlNode(p5Node, parent, context));
    }

    return htmlNodes;
}

function parseHtmlNode(
    p5Node: LocatedElement,
    parent: HtmlNode | undefined,
    context: ParseHtmlContext,
): HtmlNode {
    const base: IHtmlNodeBase = {
        tagName: p5Node.tagName.toLowerCase(),
        selfClosed: isSelfClosed(p5Node),
        attributes: [],
        location: makeHtmlNodeLocation(p5Node),
        children: [],
        document: context.document,
        parent,
    };

    let htmlNode: HtmlNode;

    // Children of <style> and <svg> are not modeled.
    if (base.tagName === "style") {
        htmlNode = { kind: HtmlNodeKind.STYLE, ...base };
    } else if (base.tagName === "svg") {
        htmlNode = { kind: HtmlNodeKind.SVG, ...base };
    } else {
        htmlNode = { kind: HtmlNodeKind.NODE, ...base };
        htmlNode.children = parseHtmlNodes(p5Node.childNodes, htmlNode, context);
    }

    htmlNode.attributes = p5Node.attrs
        .map((attr) => parseHtmlNodeAttr(p5Node, attr, htmlNode, context))
        .filter((attr): attr is HtmlNodeAttr => attr !== undefined);

    return htmlNode;
}

function isSelfClosed(p5Node: LocatedElement): boolean {
    const location = p5Node.sourceCodeLocation;

    return p5Node.childNodes.length === 0 && location.startTag.endOffset === location.endOffset;
}

function makeHtmlNodeLocation(p5Node: LocatedElement): IHtmlNodeSourceCodeLocation {
    const { startOffset, endOffset, startTag, endTag } = p5Node.sourceCodeLocation;

    return {
        start: startOffset,
        end: endOffset,
        name: {
            start: startTag.startOffset + 1,
            end: startTag.startOffset + 1 + p5Node.tagName.length,
        },
        startTag: { start: startTag.startOffset, end: startTag.endOffset },
        endTag: endTag ? { start: endTag.startOffset, end: endTag.endOffset } : undefined,
    };
}

/**
 * Location of an attribute in the start tag.
 *
 * parse5 keys locations by the lowercased source name even where it preserves
 * case on the attribute itself (SVG), so the lookup lowercases explicitly.
 */
function getAttrLocation(p5Node: LocatedElement, p5Attr: P5Attribute): P5Location | undefined {
    const key = `${p5Attr.prefix ? `${p5Attr.prefix}:` : ""}${p5Attr.name}`.toLowerCase();

    return p5Node.sourceCodeLocation.attrs?.[key];
}

function parseHtmlNodeAttr(
    p5Node: LocatedElement,
    p5Attr: P5Attribute,
    htmlNode: HtmlNode,
    context: ParseHtmlContext,
): HtmlNodeAttr | undefined {
    const { name, modifier } = parseLitAttrName(p5Attr.name);
    const attrLocation = getAttrLocation(p5Node, p5Attr);

    if (!attrLocation) return undefined;

    const nameStart = attrLocation.startOffset + (modifier?.length ?? 0);
    const location: IHtmlNodeAttrSourceCodeLocation = {
        start: attrLocation.startOffset,
        end: attrLocation.endOffset,
        name: { start: nameStart, end: nameStart + name.length },
    };

    const base: IHtmlNodeAttrBase = {
        // parse5 lowercases attribute names, so ".myAttr" arrives as ".myattr".
        name: name.toLowerCase(),
        document: context.document,
        modifier,
        htmlNode,
        location,
    };

    const htmlAttr = makeHtmlAttr(base);

    htmlAttr.assignment = parseHtmlAttrAssignment(attrLocation, htmlAttr, context);

    return htmlAttr;
}

function makeHtmlAttr(base: IHtmlNodeAttrBase): HtmlNodeAttr {
    switch (base.modifier) {
        case LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER:
            return { kind: HtmlNodeAttrKind.EVENT_LISTENER, ...base, modifier: base.modifier };
        case LIT_HTML_PROP_ATTRIBUTE_MODIFIER:
            return { kind: HtmlNodeAttrKind.PROPERTY, ...base, modifier: base.modifier };
        case LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER:
            return { kind: HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE, ...base, modifier: base.modifier };
        default:
            return { kind: HtmlNodeAttrKind.ATTRIBUTE, ...base, modifier: undefined };
    }
}

function parseHtmlAttrAssignment(
    attrLocation: P5Location,
    htmlAttr: HtmlNodeAttr,
    context: ParseHtmlContext,
): HtmlNodeAttrAssignment | undefined {
    const location = getAssignmentLocation(attrLocation, htmlAttr, context);

    if (!location) {
        // An element expression (`<input ${ref(x)}>`) only has a name, holding the placeholder.
        if (/_+[0-9a-zA-Z]+_/.test(htmlAttr.name)) {
            const [expression] = context.getPartsAtOffsetRange(htmlAttr.location);

            return {
                kind: HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION,
                htmlAttr,
                location: htmlAttr.location,
                expression: expression as Expression,
            };
        }

        return { kind: HtmlNodeAttrAssignmentKind.BOOLEAN, htmlAttr };
    }

    const values = context.getPartsAtOffsetRange(location);

    if (values.length === 0) return undefined;

    if (values.length > 1) {
        return { kind: HtmlNodeAttrAssignmentKind.MIXED, location, values, htmlAttr };
    }

    const [value] = values as [VirtualDocumentPart];

    if (typeof value === "string") {
        return { kind: HtmlNodeAttrAssignmentKind.STRING, location, value, htmlAttr };
    }

    return { kind: HtmlNodeAttrAssignmentKind.EXPRESSION, location, expression: value, htmlAttr };
}

function getAssignmentLocation(
    attrLocation: P5Location,
    htmlAttr: HtmlNodeAttr,
    context: ParseHtmlContext,
): Range | undefined {
    const nameEnd = htmlAttr.location.name.end;
    const afterName = context.html.substring(nameEnd, attrLocation.endOffset);

    const firstEquals = afterName.indexOf("=");

    // attr
    if (firstEquals === -1) return undefined;

    const firstQuote = /^[\s=]*['"]/.exec(afterName);
    const lastQuote = /['"]\s*$/.exec(afterName);

    // attr=value | attr=value" | attr="value
    if (!firstQuote || !lastQuote) {
        return { start: nameEnd + firstEquals + 1, end: attrLocation.endOffset };
    }

    // attr="value"
    return { start: nameEnd + firstQuote[0].length, end: nameEnd + lastQuote.index };
}
