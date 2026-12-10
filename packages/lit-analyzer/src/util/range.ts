/**
 * @file Range construction and conversion between document and source file coordinates.
 */

import type { TextDocument } from "#parse/document/text-document";
import type { HtmlNode, HtmlNodeAttr } from "#types/html-node";
import type { DocumentRange, Range, SourceFileRange } from "#types/range";

import type { Node } from "typescript/ast";

export function makeSourceFileRange(range: Range): SourceFileRange {
    return range as SourceFileRange;
}

export function makeDocumentRange(range: Range): DocumentRange {
    return range as DocumentRange;
}

export function rangeFromHtmlNodeAttr(htmlAttr: HtmlNodeAttr): SourceFileRange {
    return documentRangeToSFRange(htmlAttr.document, htmlAttr.location.name);
}

export function rangeFromHtmlNode(htmlNode: HtmlNode): SourceFileRange {
    return documentRangeToSFRange(htmlNode.document, htmlNode.location.name);
}

export function rangeFromNode(node: Node): SourceFileRange {
    return makeSourceFileRange({ start: node.getStart(), end: node.getEnd() });
}

export function documentRangeToSFRange(document: TextDocument, range: Range): SourceFileRange {
    return makeSourceFileRange({
        start: document.virtualDocument.documentOffsetToSFPosition(range.start),
        end: document.virtualDocument.documentOffsetToSFPosition(range.end),
    });
}

export function sfRangeToDocumentRange(document: TextDocument, range: Range): DocumentRange {
    return makeDocumentRange({
        start: document.virtualDocument.sfPositionToDocumentOffset(range.start),
        end: document.virtualDocument.sfPositionToDocumentOffset(range.end),
    });
}

/**
 * Whether a position or range lies within `{ start, end }`, inclusive.
 */
export function intersects(position: number | Range, { start, end }: Range): boolean {
    if (typeof position === "number") {
        return start <= position && position <= end;
    }

    return start <= position.start && position.end <= end;
}
