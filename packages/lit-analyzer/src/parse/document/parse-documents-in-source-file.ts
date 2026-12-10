/**
 * @file Turns every html/css tagged template in a source file into a text document.
 */

import { HtmlDocument } from "#parse/document/html-document";
import { parseHtmlDocument } from "#parse/document/parse-html-document";
import { CssDocument, type TextDocument } from "#parse/document/text-document";
import { VirtualAstCssDocument } from "#parse/document/virtual-document";
import {
    findTaggedTemplateAtPosition,
    findTaggedTemplates,
} from "#parse/tagged-template/find-tagged-templates";
import { HtmlNodeKind, type IHtmlNodeStyleTag } from "#types/html-node";
import type { SourceFilePosition } from "#types/range";
import { documentRangeToSFRange, intersects, makeDocumentRange } from "#util/range";

import type { SourceFile, TaggedTemplateExpression } from "typescript/ast";

export interface ParseDocumentOptions {
    cssTags: readonly string[];
    htmlTags: readonly string[];
}

/**
 * All documents in a file, including CSS documents nested in `<style>` tags.
 */
export function parseDocumentsInSourceFile(
    sourceFile: SourceFile,
    options: ParseDocumentOptions,
): TextDocument[] {
    const tags = [...options.cssTags, ...options.htmlTags];

    return findTaggedTemplates(sourceFile, tags).flatMap((template) => {
        const document = taggedTemplateToDocument(template, options);

        return [document, ...nestedStyleDocuments(document)];
    });
}

/**
 * The innermost document at `position`, preferring a `<style>` document over its HTML host.
 */
export function parseDocumentAtPosition(
    sourceFile: SourceFile,
    options: ParseDocumentOptions,
    position: SourceFilePosition,
): TextDocument | undefined {
    const tags = [...options.cssTags, ...options.htmlTags];
    const template = findTaggedTemplateAtPosition(sourceFile, tags, position);

    if (!template) return undefined;

    const document = taggedTemplateToDocument(template, options);

    return nestedStyleDocumentAt(document, position) ?? document;
}

function taggedTemplateToDocument(
    template: TaggedTemplateExpression,
    { cssTags }: ParseDocumentOptions,
): TextDocument {
    if (cssTags.includes(template.tag.getText())) {
        return new CssDocument(new VirtualAstCssDocument(template));
    }

    return parseHtmlDocument(template);
}

function* styleNodes(document: TextDocument): Generator<IHtmlNodeStyleTag> {
    if (!(document instanceof HtmlDocument)) return;

    for (const node of document.rootNodes) {
        if (node.kind === HtmlNodeKind.STYLE && node.location.endTag) yield node;
    }
}

function nestedStyleDocuments(document: TextDocument): CssDocument[] {
    return Array.from(styleNodes(document), (node) =>
        styleNodeToCssDocument(document as HtmlDocument, node),
    ).filter((doc): doc is CssDocument => doc !== undefined);
}

function nestedStyleDocumentAt(
    document: TextDocument,
    position: SourceFilePosition,
): CssDocument | undefined {
    const offset = document.virtualDocument.sfPositionToDocumentOffset(position);

    for (const node of styleNodes(document)) {
        const content = { start: node.location.startTag.end, end: node.location.endTag!.start };

        if (intersects(offset, content)) {
            return styleNodeToCssDocument(document as HtmlDocument, node);
        }
    }

    return undefined;
}

function styleNodeToCssDocument(
    htmlDocument: HtmlDocument,
    styleNode: IHtmlNodeStyleTag,
): CssDocument | undefined {
    if (!styleNode.location.endTag) return undefined;

    const parts = htmlDocument.virtualDocument.getPartsAtDocumentRange(
        makeDocumentRange({
            start: styleNode.location.startTag.start,
            end: styleNode.location.endTag.start,
        }),
    );

    return new CssDocument(
        new VirtualAstCssDocument(
            parts,
            documentRangeToSFRange(htmlDocument, styleNode.location.startTag),
            htmlDocument.virtualDocument.fileName,
        ),
    );
}
