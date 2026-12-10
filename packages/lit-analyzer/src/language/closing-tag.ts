/**
 * @file The closing tag to insert after typing `>` or `</` in an HTML template.
 */

import { createRequire } from "node:module";

import type { HtmlDocument } from "#parse/document/html-document";
import type { LitClosingTagInfo } from "#types/language";
import type { DocumentOffset } from "#types/range";

// The UMD entry hides its re-exports from Node's ESM named-export detection.
const { getLanguageService, TextDocument } = createRequire(import.meta.url)(
    "vscode-html-languageservice",
) as typeof import("vscode-html-languageservice");

let service: ReturnType<typeof getLanguageService> | undefined;

export function closingTagAtOffset(
    document: HtmlDocument,
    offset: DocumentOffset,
): LitClosingTagInfo | undefined {
    service ??= getLanguageService();

    const text = TextDocument.create(
        "untitled://embedded.html",
        "html",
        1,
        document.virtualDocument.text,
    );
    const completion = service.doTagComplete(
        text,
        text.positionAt(offset),
        service.parseHTMLDocument(text),
    );

    if (!completion) return undefined;

    // Snippet placeholders such as `$0` are not part of the text.
    return { newText: completion.replace(/\$\d/g, "") };
}
