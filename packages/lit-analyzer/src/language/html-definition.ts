/**
 * @file Go-to-definition from tags and attributes to component declarations.
 */

import type { LanguageContext } from "#language/context";
import { tagNameRangeAtOffset } from "#language/html-quick-info";
import type { HtmlDocument } from "#parse/document/html-document";
import { isHTMLNode } from "#types/html-node";
import type { LitDefinition, LitDefinitionTarget } from "#types/language";
import type { DocumentOffset } from "#types/range";
import { getNodeIdentifier } from "#util/ast";
import { rangeFromHtmlNodeAttr, rangeFromNode } from "#util/range";

import type { Node } from "typescript/ast";

export function definitionTargetForNode(node: Node, name?: string): LitDefinitionTarget {
    const target = getNodeIdentifier(node) ?? node;

    return { fileName: target.getSourceFile().fileName, range: rangeFromNode(target), name };
}

export function definitionAtOffset(
    document: HtmlDocument,
    offset: DocumentOffset,
    { htmlStore }: LanguageContext,
): LitDefinition | undefined {
    const hit = document.htmlNodeOrAttrAtOffset(offset);

    if (!hit) return undefined;

    if (isHTMLNode(hit)) {
        const node = htmlStore.getHtmlTag(hit)?.declaration?.node;

        if (!node) return undefined;

        return {
            fromRange: tagNameRangeAtOffset(document, hit, offset),
            targets: [definitionTargetForNode(node)],
        };
    }

    const target = htmlStore.getHtmlAttrTarget(hit);
    const node = target?.declaration?.node;

    if (!target || !node) return undefined;

    return {
        fromRange: rangeFromHtmlNodeAttr(hit),
        targets: [definitionTargetForNode(node, target.name)],
    };
}
