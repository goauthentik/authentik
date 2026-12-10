/**
 * @file Hover information for tags, attributes, properties, events and slot names in HTML
 *   templates.
 */

import type { LanguageContext } from "#language/context";
import type { HtmlDocument } from "#parse/document/html-document";
import {
    descriptionForTarget,
    documentationForHtmlTag,
    targetKindAndTypeText,
} from "#parse/html-data/html-tag";
import { HtmlNodeAttrAssignmentKind, type HtmlNode, isHTMLNode } from "#types/html-node";
import type { LitQuickInfo } from "#types/language";
import type { DocumentOffset } from "#types/range";
import { documentRangeToSFRange, intersects, rangeFromHtmlNodeAttr } from "#util/range";

export function quickInfoAtOffset(
    document: HtmlDocument,
    offset: DocumentOffset,
    { htmlStore, checker }: LanguageContext,
): LitQuickInfo | undefined {
    const hit = document.htmlNodeOrAttrAtOffset(offset);

    if (hit && isHTMLNode(hit)) {
        const htmlTag = htmlStore.getHtmlTag(hit);

        if (!htmlTag) return undefined;

        return {
            range: tagNameRangeAtOffset(document, hit, offset),
            primaryInfo: `<${hit.tagName}>`,
            secondaryInfo: documentationForHtmlTag(htmlTag, { markdown: true }),
        };
    }

    if (hit) {
        const target = htmlStore.getHtmlAttrTarget(hit);

        if (!target) return undefined;

        return {
            range: rangeFromHtmlNodeAttr(hit),
            primaryInfo: targetKindAndTypeText(target, { modifier: hit.modifier, checker }),
            secondaryInfo: descriptionForTarget(target, { markdown: true }),
        };
    }

    const assigned = document.htmlAttrAssignmentAtOffset(offset);
    const assignment = assigned?.assignment;

    if (
        !assigned ||
        assigned.name !== "slot" ||
        !assigned.htmlNode.parent ||
        assignment?.kind !== HtmlNodeAttrAssignmentKind.STRING
    ) {
        return undefined;
    }

    const slot = htmlStore.getAllSlotsForTag(assigned.htmlNode.parent).get(assignment.value);

    if (!slot) return undefined;

    return {
        range: documentRangeToSFRange(document, assignment.location),
        primaryInfo: `(slot) ${slot.name || "(default)"}`,
        secondaryInfo: slot.description,
    };
}

/**
 * The tag name range under `offset`, in the start or the end tag.
 */
export function tagNameRangeAtOffset(
    document: HtmlDocument,
    node: HtmlNode,
    offset: DocumentOffset,
): ReturnType<typeof documentRangeToSFRange> {
    const { endTag, name } = node.location;

    if (endTag && intersects(offset, endTag)) {
        return documentRangeToSFRange(document, { start: endTag.start + 2, end: endTag.end - 1 });
    }

    return documentRangeToSFRange(document, name);
}
