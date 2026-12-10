/**
 * @file The `no-invalid-css` rule, backed by the VS Code SCSS language service.
 */

import { createRequire } from "node:module";

import type { CssDocument } from "#parse/document/text-document";
import { documentationForHtmlTag } from "#parse/html-data/html-tag";
import type { HtmlStore } from "#store/html-store";
import type { LitDiagnostic } from "#types/diagnostic";
import { documentRangeToSFRange } from "#util/range";

import type { SourceFile } from "typescript/ast";
import type { ICSSDataProvider, IPseudoClassData } from "vscode-css-languageservice";

// The UMD entry hides its re-exports from Node's ESM named-export detection.
const { DiagnosticSeverity, getSCSSLanguageService, TextDocument } = createRequire(import.meta.url)(
    "vscode-css-languageservice",
) as typeof import("vscode-css-languageservice");

/**
 * Serves custom element names as pseudo classes so `:host(my-element)` style
 * selectors validate, plus the nonstandard `::theme` pseudo element.
 */
class LitCssDataProvider implements ICSSDataProvider {
    public pseudoClasses: IPseudoClassData[] = [];

    public provideProperties() {
        return [];
    }

    public provideAtDirectives() {
        return [];
    }

    public providePseudoClasses(): IPseudoClassData[] {
        return this.pseudoClasses;
    }

    public providePseudoElements() {
        return [
            {
                browsers: [],
                description: `Unlike ::part, ::theme matches elements parts with that theme name, anywhere in the document.`,
                name: "::theme",
                status: "nonstandard" as const,
            },
        ];
    }
}

// Vendor-prefix checks are compatibility advice, not invalid CSS.
const VALIDATION_SETTINGS = {
    validate: true,
    lint: { vendorPrefix: "ignore", compatibleVendorPrefixes: "ignore" },
} as const;

export class CssValidator {
    #provider = new LitCssDataProvider();
    #service = getSCSSLanguageService({ customDataProviders: [this.#provider] });

    public constructor(htmlStore: HtmlStore) {
        this.#provider.pseudoClasses = Array.from(htmlStore.getGlobalTags())
            .filter((tag) => !tag.builtIn)
            .map((tag) => ({
                browsers: [],
                description: documentationForHtmlTag(tag),
                name: tag.tagName,
                status: "standard" as const,
            }));
    }

    public getDiagnostics(document: CssDocument, file: SourceFile): LitDiagnostic[] {
        const text = TextDocument.create(
            "untitled://embedded.css",
            "css",
            1,
            document.virtualDocument.text,
        );

        // One-line snippets like css`100px` are not stylesheets.
        if (!text.getText().includes("\n")) return [];

        const stylesheet = this.#service.parseStylesheet(text);

        return this.#service
            .doValidation(text, stylesheet, VALIDATION_SETTINGS)
            .filter(
                (diagnostic) =>
                    diagnostic.range.start.line !== 0 &&
                    diagnostic.range.start.line < text.lineCount - 1,
            )
            .map((diagnostic) => ({
                severity: diagnostic.severity === DiagnosticSeverity.Error ? "error" : "warning",
                source: "no-invalid-css",
                location: documentRangeToSFRange(document, {
                    start: text.offsetAt(diagnostic.range.start),
                    end: text.offsetAt(diagnostic.range.end),
                }),
                message: diagnostic.message,
                file,
            }));
    }
}
