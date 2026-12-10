/**
 * @file Completions, hover and definitions in CSS templates, backed by the VS Code CSS language
 *   service.
 */

import { createRequire } from "node:module";

import type { LanguageContext } from "#language/context";
import { definitionTargetForNode } from "#language/html-definition";
import { getPositionContextInDocument, grabWordInDirection } from "#language/position-context";
import type { CssDocument } from "#parse/document/text-document";
import {
    documentationForCssPart,
    documentationForCssProperty,
    documentationForHtmlTag,
} from "#parse/html-data/html-tag";
import type { HtmlStore } from "#store/html-store";
import type { LitCompletion, LitDefinition, LitQuickInfo, LitTargetKind } from "#types/language";
import type { DocumentOffset } from "#types/range";
import { documentRangeToSFRange } from "#util/range";

import type {
    CompletionItemKind as CompletionItemKindType,
    ICSSDataProvider,
    IPseudoClassData,
} from "vscode-css-languageservice";

// The UMD entry hides its re-exports from Node's ESM named-export detection.
const cssLanguageService = createRequire(import.meta.url)(
    "vscode-css-languageservice",
) as typeof import("vscode-css-languageservice");
const { CompletionItemKind, getCSSLanguageService, InsertTextFormat, TextDocument } =
    cssLanguageService;

/**
 * Serves custom element names as pseudo classes and the nonstandard `::theme` pseudo element.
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

const KIND_MAP: Partial<Record<CompletionItemKindType, LitTargetKind>> = {
    [CompletionItemKind.Method]: "memberFunctionElement",
    [CompletionItemKind.Function]: "functionElement",
    [CompletionItemKind.Constructor]: "constructorImplementationElement",
    [CompletionItemKind.Field]: "variableElement",
    [CompletionItemKind.Variable]: "variableElement",
    [CompletionItemKind.Class]: "classElement",
    [CompletionItemKind.Interface]: "interfaceElement",
    [CompletionItemKind.Module]: "moduleElement",
    [CompletionItemKind.Property]: "memberVariableElement",
    [CompletionItemKind.Unit]: "constElement",
    [CompletionItemKind.Value]: "constElement",
    [CompletionItemKind.Enum]: "enumElement",
    [CompletionItemKind.Keyword]: "keyword",
    [CompletionItemKind.Color]: "constElement",
    [CompletionItemKind.Reference]: "alias",
    [CompletionItemKind.File]: "moduleElement",
};

function textOf(content: string | { value: string } | undefined): string | undefined {
    return typeof content === "string" || content === undefined ? content : content.value;
}

export class CssLanguage {
    #provider = new LitCssDataProvider();
    #service = getCSSLanguageService({ customDataProviders: [this.#provider] });
    #pseudoClassKey = "";

    /**
     * Rebuilds the service's data only when the set of custom elements changed.
     */
    #update(htmlStore: HtmlStore): void {
        const tags = Array.from(htmlStore.getGlobalTags()).filter((tag) => !tag.builtIn);
        const key = tags.map((tag) => tag.tagName).join(",");

        if (key === this.#pseudoClassKey) return;

        this.#pseudoClassKey = key;
        this.#provider.pseudoClasses = tags.map((tag) => ({
            browsers: [],
            description: documentationForHtmlTag(tag),
            name: tag.tagName,
            status: "standard" as const,
        }));
        this.#service.setDataProviders(true, [this.#provider]);
    }

    #parse(document: CssDocument) {
        const text = TextDocument.create(
            "untitled://embedded.css",
            "css",
            1,
            document.virtualDocument.text,
        );

        return { text, stylesheet: this.#service.parseStylesheet(text) };
    }

    public getCompletions(
        document: CssDocument,
        offset: DocumentOffset,
        { htmlStore }: LanguageContext,
    ): LitCompletion[] {
        this.#update(htmlStore);

        const position = getPositionContextInDocument(document, offset);
        const { text: documentText } = document.virtualDocument;
        let { leftWord } = position;

        // A pseudo selector's colons belong to its name.
        if (position.beforeWord === ":") {
            const colons = grabWordInDirection({
                startOffset: offset - leftWord.length,
                stopChar: /[^:]/,
                direction: "left",
                text: documentText,
            });

            leftWord = colons + leftWord;
        }

        const wordRange = documentRangeToSFRange(document, {
            start: offset - leftWord.length,
            end: offset + position.rightWord.length,
        });
        const { text, stylesheet } = this.#parse(document);
        const list = this.#service.doComplete(text, text.positionAt(offset), stylesheet);

        const completions: LitCompletion[] = list.items.map((item) => {
            const edit = item.textEdit && "range" in item.textEdit ? item.textEdit : undefined;

            return {
                name: item.label,
                kind: (item.kind !== undefined && KIND_MAP[item.kind]) || "unknown",
                kindModifiers: item.kind === CompletionItemKind.Color ? "color" : undefined,
                insert: edit?.newText ?? item.insertText ?? item.label,
                snippet: item.insertTextFormat === InsertTextFormat.Snippet,
                sortText: item.sortText,
                range: edit
                    ? documentRangeToSFRange(document, {
                          start: text.offsetAt(edit.range.start),
                          end: text.offsetAt(edit.range.end),
                      })
                    : wordRange,
                documentation: () => textOf(item.documentation),
            };
        });

        const names = new Set(completions.map((completion) => completion.name));

        for (const cssProperty of htmlStore.getAllCssPropertiesForTag("").values()) {
            if (names.has(cssProperty.name)) continue;

            completions.push({
                kind: "variableElement",
                name: cssProperty.name,
                insert: cssProperty.name,
                sortText: leftWord.startsWith("-") ? "0" : "e_0",
                range: wordRange,
                documentation: () => documentationForCssProperty(cssProperty),
            });
        }

        if (
            position.beforeWord === "(" &&
            this.#pseudoNameBefore(documentText, offset, leftWord) === "part"
        ) {
            for (const cssPart of htmlStore.getAllCssPartsForTag("").values()) {
                completions.push({
                    kind: "variableElement",
                    name: cssPart.name,
                    insert: cssPart.name,
                    sortText: "0",
                    range: wordRange,
                    documentation: () => documentationForCssPart(cssPart),
                });
            }
        }

        return completions;
    }

    #pseudoNameBefore(text: string, offset: DocumentOffset, leftWord: string): string {
        return grabWordInDirection({
            startOffset: offset - leftWord.length - 1,
            stopChar: /[^-A-Za-z]/,
            direction: "left",
            text,
        });
    }

    public getQuickInfo(
        document: CssDocument,
        offset: DocumentOffset,
        { htmlStore }: LanguageContext,
    ): LitQuickInfo | undefined {
        this.#update(htmlStore);

        const position = getPositionContextInDocument(document, offset);
        const range = documentRangeToSFRange(document, {
            start: offset - position.leftWord.length,
            end: offset + position.rightWord.length,
        });

        if (position.word.startsWith("--")) {
            const cssProperty = htmlStore.getAllCssPropertiesForTag("").get(position.word);

            if (cssProperty) {
                return {
                    range,
                    primaryInfo: `(css property) ${cssProperty.name}`,
                    secondaryInfo: documentationForCssProperty(cssProperty),
                };
            }
        }

        if (
            position.beforeWord === "(" &&
            this.#pseudoNameBefore(position.text, offset, position.leftWord) === "part"
        ) {
            const cssPart = htmlStore.getAllCssPartsForTag("").get(position.word);

            if (cssPart) {
                return {
                    range,
                    primaryInfo: `(css part) ${cssPart.name}`,
                    secondaryInfo: documentationForCssPart(cssPart),
                };
            }
        }

        const { text, stylesheet } = this.#parse(document);
        const hover = this.#service.doHover(text, text.positionAt(offset), stylesheet);

        if (!hover?.range) return undefined;

        const contents = Array.isArray(hover.contents) ? hover.contents : [hover.contents];
        const code: string[] = [];
        const markdown: string[] = [];

        for (const content of contents) {
            if (typeof content === "object" && "language" in content) code.push(content.value);
            else markdown.push(textOf(content) ?? "");
        }

        return {
            primaryInfo: code.join("\n\n"),
            secondaryInfo: markdown.join("\n\n") || undefined,
            range: documentRangeToSFRange(document, {
                start: text.offsetAt(hover.range.start),
                end: text.offsetAt(hover.range.end),
            }),
        };
    }

    public getDefinition(
        document: CssDocument,
        offset: DocumentOffset,
        { htmlStore, definitionStore }: LanguageContext,
    ): LitDefinition | undefined {
        const { word, leftWord } = getPositionContextInDocument(document, offset);
        const start = offset - leftWord.length;
        const fromRange = documentRangeToSFRange(document, { start, end: start + word.length });

        if (word.startsWith("-")) {
            const cssProperty = htmlStore.getAllCssPropertiesForTag("").get(word);
            const nodes = (cssProperty?.related ?? (cssProperty ? [cssProperty] : []))
                .map((property) => property.declaration?.declaration?.node)
                .filter((node) => node !== undefined);

            if (nodes.length === 0) return undefined;

            return { fromRange, targets: nodes.map((node) => definitionTargetForNode(node)) };
        }

        const node = definitionStore.getDefinitionForTagName(word)?.declaration?.node;

        if (!node) return undefined;

        return { fromRange, targets: [definitionTargetForNode(node)] };
    }
}
