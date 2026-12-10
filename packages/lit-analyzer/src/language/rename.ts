/**
 * @file Renaming custom element tag names across templates and their definitions.
 */

import type { LanguageContext } from "#language/context";
import { tagNameRangeAtOffset } from "#language/html-quick-info";
import { HtmlDocument } from "#parse/document/html-document";
import { parseDocumentsInSourceFile } from "#parse/document/parse-documents-in-source-file";
import { isHTMLNode } from "#types/html-node";
import type { LitRenameInfo, LitRenameLocation } from "#types/language";
import type { DocumentOffset, SourceFilePosition } from "#types/range";
import { findChild } from "#util/ast";
import { isCustomElementTagName } from "#util/is-valid-name";
import { documentRangeToSFRange, makeSourceFileRange } from "#util/range";

import { getTokenAtPosition, type Node, type SourceFile } from "typescript/ast";
import { isNoSubstitutionTemplateLiteral, isStringLiteral } from "typescript/ast/is";

function isStringLiteralLike(node: Node): node is Node & { text: string } {
    return isStringLiteral(node) || isNoSubstitutionTemplateLiteral(node);
}

/**
 * Text range of a string literal without its quotes.
 */
function literalContentRange(node: Node) {
    return makeSourceFileRange({ start: node.getStart() + 1, end: node.getEnd() - 1 });
}

export function renameInfoInHtmlDocument(
    document: HtmlDocument,
    offset: DocumentOffset,
): LitRenameInfo | undefined {
    const hit = document.htmlNodeOrAttrAtOffset(offset);

    if (!hit || !isHTMLNode(hit) || !isCustomElementTagName(hit.tagName)) return undefined;

    return {
        kind: "label",
        displayName: hit.tagName,
        fullDisplayName: hit.tagName,
        range: tagNameRangeAtOffset(document, hit, offset),
    };
}

/**
 * Rename info for the tag name literal of a definition, e.g. `customElements.define("my-element",
 * ...)`.
 */
export function renameInfoAtDefinition(
    sourceFile: SourceFile,
    position: SourceFilePosition,
    { definitionStore }: LanguageContext,
): LitRenameInfo | undefined {
    const token = getTokenAtPosition(sourceFile, position);

    if (!isStringLiteralLike(token)) return undefined;

    const tagName = token.text;
    const definition = definitionStore.getDefinitionForTagName(tagName);

    if (!definition) return undefined;

    const isTagNameNode = Array.from(definition.tagNameNodes).some(
        (node) => findChild(node, (child) => child === token) !== undefined,
    );

    if (!isTagNameNode) return undefined;

    return {
        kind: "label",
        displayName: tagName,
        fullDisplayName: tagName,
        range: literalContentRange(token),
    };
}

export function renameLocationsForTagName(
    tagName: string,
    { program, config, definitionStore }: LanguageContext,
): LitRenameLocation[] {
    const locations: LitRenameLocation[] = [];
    const seen = new Set<string>();
    const push = (location: LitRenameLocation) => {
        const id = `${location.fileName}:${location.range.start}`;

        if (seen.has(id)) return;

        seen.add(id);
        locations.push(location);
    };

    for (const fileName of program.getSourceFileNames()) {
        const sourceFile = program.getSourceFile(fileName);

        if (!sourceFile || !sourceFile.text.includes(tagName)) continue;
        if (program.isSourceFileDefaultLibrary(sourceFile)) continue;

        const documents = parseDocumentsInSourceFile(sourceFile, {
            htmlTags: config.htmlTemplateTags,
            cssTags: config.cssTemplateTags,
        });

        for (const document of documents) {
            if (!(document instanceof HtmlDocument)) continue;

            for (const node of document.nodes()) {
                if (node.tagName !== tagName) continue;

                push({ fileName, range: documentRangeToSFRange(document, node.location.name) });

                const { endTag } = node.location;

                if (endTag) {
                    push({
                        fileName,
                        range: documentRangeToSFRange(document, {
                            start: endTag.start + 2,
                            end: endTag.end - 1,
                        }),
                    });
                }
            }
        }
    }

    const definition = definitionStore.getDefinitionForTagName(tagName);

    for (const node of definition?.tagNameNodes ?? []) {
        const literal = findChild(
            node,
            (child) => isStringLiteralLike(child) && child.text === tagName,
        );

        if (literal) {
            push({
                fileName: literal.getSourceFile().fileName,
                range: literalContentRange(literal),
            });
        }
    }

    return locations;
}
