/**
 * @file Folding regions for elements with children in HTML templates.
 */

import type { HtmlDocument } from "#parse/document/html-document";
import { type LitOutliningSpan, LitOutliningSpanKind } from "#types/language";
import { documentRangeToSFRange } from "#util/range";

export function outliningSpans(document: HtmlDocument): LitOutliningSpan[] {
    const spans: LitOutliningSpan[] = [];

    for (const node of document.nodes()) {
        const { endTag, startTag } = node.location;

        if (!endTag) continue;

        // The span ends before the closing tag so it stays visible when folded.
        const lastChild = node.children.at(-1);
        const end = lastChild
            ? (lastChild.location.endTag?.end ?? lastChild.location.startTag.end)
            : endTag.start;

        spans.push({
            autoCollapse: false,
            bannerText: node.tagName,
            kind: LitOutliningSpanKind.Code,
            location: documentRangeToSFRange(document, { start: startTag.end, end }),
        });
    }

    return spans;
}
