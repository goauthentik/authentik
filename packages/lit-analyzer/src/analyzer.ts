/**
 * @file Produces diagnostics for the Lit templates and components in a program.
 */

import {
    isRuleDisabled,
    type LitAnalyzerConfig,
    type LitAnalyzerUserConfig,
    litDiagnosticRuleSeverity,
    makeConfig,
    ruleIdCode,
} from "#config";
import { CssValidator } from "#css/css-diagnostics";
import { getBuiltInHtmlCollection } from "#data/built-in-html-collection";
import { getUserConfigHtmlCollection } from "#data/user-config-html-collection";
import { closingTagAtOffset } from "#language/closing-tag";
import type { LanguageContext } from "#language/context";
import { CssLanguage } from "#language/css-language";
import { completionsAtOffset } from "#language/html-completions";
import { definitionAtOffset } from "#language/html-definition";
import { quickInfoAtOffset } from "#language/html-quick-info";
import { outliningSpans } from "#language/outlining";
import {
    renameInfoAtDefinition,
    renameInfoInHtmlDocument,
    renameLocationsForTagName,
} from "#language/rename";
import { parseDependencies } from "#parse/dependencies/parse-dependencies";
import { HtmlDocument } from "#parse/document/html-document";
import {
    parseDocumentAtPosition,
    parseDocumentsInSourceFile,
} from "#parse/document/parse-documents-in-source-file";
import { CssDocument, type TextDocument } from "#parse/document/text-document";
import {
    convertAnalyzeResultToHtmlCollection,
    convertComponentDeclarationToHtmlTag,
} from "#parse/html-data/convert-component-definitions";
import type { HtmlDataCollection } from "#parse/html-data/html-tag";
import { findTaggedTemplateAtPosition } from "#parse/tagged-template/find-tagged-templates";
import { ALL_RULES } from "#rules/all-rules";
import type { RuleModule } from "#rules/rule";
import {
    type ReportedRuleDiagnostic,
    type RuleBaseContext,
    RuleCollection,
} from "#rules/rule-collection";
import { DefinitionStore } from "#store/definition-store";
import { DependencyStore } from "#store/dependency-store";
import { HtmlDataSourceKind, HtmlStore } from "#store/html-store";
import type { LitDiagnostic } from "#types/diagnostic";
import type {
    LitClosingTagInfo,
    LitCompletion,
    LitCompletionDetails,
    LitDefinition,
    LitOutliningSpan,
    LitQuickInfo,
    LitRenameInfo,
    LitRenameLocation,
} from "#types/language";
import type { SourceFilePosition } from "#types/range";

import {
    type AnalyzerCache,
    type AnalyzerConfig,
    type AnalyzerResult,
    analyzeHTMLElement,
    analyzeSourceFile,
    type ComponentDeclaration,
    createAnalyzerCache,
} from "@goauthentik/web-component-analyzer";

import type { SourceFile } from "typescript/ast";
import { isTemplateExpression } from "typescript/ast/is";
import type { Checker, Program } from "typescript/sync";

export interface LitAnalyzerOptions {
    program: Program;
    checker: Checker;
    config?: LitAnalyzerUserConfig;
    rules?: readonly RuleModule[];
}

const COMPONENT_ANALYSIS: AnalyzerConfig = {
    features: ["event", "member", "method", "slot", "csspart", "cssproperty"],
    analyzeDefaultLib: true,
    analyzeDependencies: true,
    analyzeAllDeclarations: false,
    excludedDeclarationNames: ["HTMLElement"],
};

interface AnalyzedFile {
    sourceFile: SourceFile;
    result: AnalyzerResult;
    declarations: (ComponentDeclaration | undefined)[];
    collection: HtmlDataCollection;
    kind: HtmlDataSourceKind;
    external: boolean;
}

/**
 * Analyzes a program. Components in every file of the program are collected on
 * first use; {@linkcode LitAnalyzer.update} moves to a newer program of the same
 * project and re-analyzes only what changed.
 */
export class LitAnalyzer {
    public readonly config: LitAnalyzerConfig;
    public readonly htmlStore = new HtmlStore();
    public readonly definitionStore = new DefinitionStore();
    public readonly dependencyStore = new DependencyStore();

    protected rules: RuleCollection;
    #program: Program;
    #checker: Checker;
    #cache: AnalyzerCache = createAnalyzerCache();
    #files = new Map<string, AnalyzedFile>();
    /**
     * Files that declare no elements; asking the program costs a request per file.
     */
    #skippedFiles = new WeakSet<SourceFile>();
    #componentsAnalyzed = false;
    #htmlElementAnalyzed = false;
    #cssValidator: CssValidator | undefined;
    #cssLanguage: CssLanguage | undefined;

    public constructor({ program, checker, config = {}, rules = ALL_RULES }: LitAnalyzerOptions) {
        this.#program = program;
        this.#checker = checker;
        this.config = makeConfig(config);
        this.rules = new RuleCollection(rules);

        this.htmlStore.absorbCollection(getBuiltInHtmlCollection(), HtmlDataSourceKind.BUILT_IN);
        this.htmlStore.absorbCollection(
            getUserConfigHtmlCollection(this.config, console),
            HtmlDataSourceKind.USER,
        );
    }

    public get program(): Program {
        return this.#program;
    }

    public get checker(): Checker {
        return this.#checker;
    }

    /**
     * Move to a newer program of the same project. Analysis of files whose
     * source file is unchanged is kept; the previous program may be disposed
     * once this returns.
     */
    public update({ program, checker }: Pick<LitAnalyzerOptions, "program" | "checker">): void {
        if (program === this.#program && checker === this.#checker) return;

        this.#program = program;
        this.#checker = checker;
        this.#componentsAnalyzed = false;
        this.dependencyStore.clear();
    }

    /**
     * Collects component definitions from every file in the program.
     */
    public analyzeComponents(): void {
        if (this.#componentsAnalyzed) return;

        this.#componentsAnalyzed = true;

        const previous = this.#files;

        this.#files = new Map();

        for (const fileName of this.#program.getSourceFileNames()) {
            const sourceFile = this.#program.getSourceFile(fileName);

            if (!sourceFile) continue;

            const analyzed = this.#analyzeComponentsInFile(sourceFile, previous.get(fileName));

            if (analyzed) this.#files.set(fileName, analyzed);
        }

        this.htmlStore.clearSource(HtmlDataSourceKind.DECLARED);
        this.htmlStore.clearSource(HtmlDataSourceKind.BUILT_IN_DECLARED);
        this.definitionStore.clear();

        for (const { sourceFile, result, collection, kind } of this.#files.values()) {
            this.definitionStore.absorbAnalysisResult(sourceFile, result);
            this.htmlStore.absorbCollection(collection, kind);
        }

        this.#analyzeHTMLElement();
    }

    /**
     * Library files never change, so `HTMLElement` is analyzed once.
     */
    #analyzeHTMLElement(): void {
        if (this.#htmlElementAnalyzed) return;

        this.#htmlElementAnalyzed = true;

        const htmlElement = analyzeHTMLElement({
            program: this.#program,
            checker: this.#checker,
            cache: this.#cache,
        });

        if (htmlElement) {
            this.htmlStore.absorbSubclassExtension(
                "HTMLElement",
                convertComponentDeclarationToHtmlTag(htmlElement, undefined),
            );
        }
    }

    #analyzeComponentsInFile(
        sourceFile: SourceFile,
        previous: AnalyzedFile | undefined,
    ): AnalyzedFile | undefined {
        if (this.#skippedFiles.has(sourceFile)) return undefined;

        const { fileName } = sourceFile;
        const reused = previous?.sourceFile === sourceFile ? previous : undefined;
        const isDefaultLibrary = reused
            ? reused.kind === HtmlDataSourceKind.BUILT_IN_DECLARED
            : this.#program.isSourceFileDefaultLibrary(sourceFile);

        // Only lib.dom.d.ts among the default libraries declares elements.
        if (
            (isDefaultLibrary && !fileName.endsWith("lib.dom.d.ts")) ||
            fileName.includes("/@types/node/")
        ) {
            this.#skippedFiles.add(sourceFile);

            return undefined;
        }

        const result = analyzeSourceFile(sourceFile, {
            program: this.#program,
            checker: this.#checker,
            // lib.dom.d.ts global features are the built-in data.
            config: { ...COMPONENT_ANALYSIS, analyzeGlobalFeatures: !isDefaultLibrary },
            cache: this.#cache,
        });
        const declarations = result.componentDefinitions.map(
            (definition) => definition.declaration,
        );

        if (
            reused &&
            reused.result.componentDefinitions === result.componentDefinitions &&
            reused.result.globalFeatures === result.globalFeatures &&
            reused.declarations.every((declaration, index) => declaration === declarations[index])
        ) {
            return reused;
        }

        const external = reused
            ? reused.external
            : !isDefaultLibrary && this.#program.isSourceFileFromExternalLibrary(sourceFile);

        return {
            sourceFile,
            result,
            declarations,
            collection: convertAnalyzeResultToHtmlCollection(result, {
                addDeclarationPropertiesAsAttributes: external,
            }),
            kind: isDefaultLibrary
                ? HtmlDataSourceKind.BUILT_IN_DECLARED
                : HtmlDataSourceKind.DECLARED,
            external,
        };
    }

    #updateDependencies(sourceFile: SourceFile): void {
        if (isRuleDisabled(this.config, "no-missing-import")) return;

        const definitions = parseDependencies(sourceFile, {
            program: this.#program,
            maxExternalDepth: this.config.maxNodeModuleImportDepth,
            maxInternalDepth: this.config.maxProjectImportDepth,
            getDefinitionsInFile: (file) => this.definitionStore.getDefinitionsInFile(file),
        });

        this.dependencyStore.absorbComponentDefinitionsForFile(sourceFile, definitions);
    }

    public getDiagnosticsInFile(sourceFile: SourceFile): LitDiagnostic[] {
        if (this.config.disable) return [];

        this.analyzeComponents();
        this.#updateDependencies(sourceFile);

        const base: RuleBaseContext = {
            program: this.#program,
            checker: this.#checker,
            file: sourceFile,
            htmlStore: this.htmlStore,
            definitionStore: this.definitionStore,
            dependencyStore: this.dependencyStore,
            config: this.config,
        };

        const reported: ReportedRuleDiagnostic[] = [];
        const diagnostics: LitDiagnostic[] = [];

        for (const definition of this.definitionStore.getDefinitionsWithDeclarationInFile(
            sourceFile,
        )) {
            reported.push(...this.rules.getDiagnosticsFromDefinition(definition, base));
        }

        for (const declaration of this.definitionStore.getComponentDeclarationsInFile(sourceFile)) {
            reported.push(...this.rules.getDiagnosticsFromDeclaration(declaration, base));
        }

        const documents = parseDocumentsInSourceFile(sourceFile, {
            htmlTags: this.config.htmlTemplateTags,
            cssTags: this.config.cssTemplateTags,
        });

        for (const document of documents) {
            if (document instanceof HtmlDocument) {
                reported.push(...this.rules.getDiagnosticsFromDocument(document, base));
            } else if (
                document instanceof CssDocument &&
                !isRuleDisabled(this.config, "no-invalid-css")
            ) {
                this.#cssValidator ??= new CssValidator(this.htmlStore);
                diagnostics.push(...this.#cssValidator.getDiagnostics(document, sourceFile));
            }
        }

        return [
            ...reported.map(({ source, diagnostic }) => ({
                location: diagnostic.location,
                message: diagnostic.message,
                fixMessage: diagnostic.fixMessage,
                suggestion: diagnostic.suggestion,
                fix: diagnostic.fix,
                source,
                file: sourceFile,
                severity: litDiagnosticRuleSeverity(this.config, source),
                code: ruleIdCode(source),
            })),
            ...diagnostics,
        ];
    }

    get #languageContext(): LanguageContext {
        return {
            program: this.#program,
            checker: this.#checker,
            config: this.config,
            htmlStore: this.htmlStore,
            definitionStore: this.definitionStore,
        };
    }

    get #css(): CssLanguage {
        this.#cssLanguage ??= new CssLanguage();

        return this.#cssLanguage;
    }

    /**
     * The template document at `position` with components analyzed, unless the
     * position is inside a `${...}` substitution.
     */
    #documentAt(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): { document: TextDocument; offset: number } | undefined {
        if (this.config.disable) return undefined;

        const tags = [...this.config.cssTemplateTags, ...this.config.htmlTemplateTags];
        const template = findTaggedTemplateAtPosition(sourceFile, tags, position);

        if (!template) return undefined;

        const { template: literal } = template;

        if (position <= literal.getStart() || position >= literal.getEnd()) return undefined;

        if (isTemplateExpression(literal)) {
            for (const span of literal.templateSpans) {
                const { expression } = span;

                if (position >= expression.getFullStart() && position <= expression.getEnd()) {
                    return undefined;
                }
            }
        }

        const document = parseDocumentAtPosition(
            sourceFile,
            { htmlTags: this.config.htmlTemplateTags, cssTags: this.config.cssTemplateTags },
            position,
        );

        if (!document) return undefined;

        this.analyzeComponents();

        return { document, offset: document.virtualDocument.sfPositionToDocumentOffset(position) };
    }

    /**
     * Completions at `position`; `undefined` outside html and css templates.
     */
    public getCompletionsAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitCompletion[] | undefined {
        const found = this.#documentAt(sourceFile, position);

        if (!found) return undefined;

        const { document, offset } = found;

        if (document instanceof HtmlDocument) {
            return completionsAtOffset(document, offset, this.#languageContext);
        }

        return this.#css.getCompletions(document, offset, this.#languageContext);
    }

    public getCompletionDetailsAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
        name: string,
    ): LitCompletionDetails | undefined {
        const completion = this.getCompletionsAtPosition(sourceFile, position)?.find(
            (candidate) => candidate.name === name,
        );
        const primaryInfo = completion?.documentation?.();

        if (!completion || primaryInfo === undefined) return undefined;

        return { name, kind: completion.kind, primaryInfo };
    }

    public getQuickInfoAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitQuickInfo | undefined {
        const found = this.#documentAt(sourceFile, position);

        if (!found) return undefined;

        const { document, offset } = found;

        if (document instanceof HtmlDocument) {
            return quickInfoAtOffset(document, offset, this.#languageContext);
        }

        return this.#css.getQuickInfo(document, offset, this.#languageContext);
    }

    public getDefinitionAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitDefinition | undefined {
        const found = this.#documentAt(sourceFile, position);

        if (!found) return undefined;

        const { document, offset } = found;

        if (document instanceof HtmlDocument) {
            return definitionAtOffset(document, offset, this.#languageContext);
        }

        return this.#css.getDefinition(document, offset, this.#languageContext);
    }

    /**
     * Rename info for a custom element tag name in a template or in its definition.
     */
    public getRenameInfoAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitRenameInfo | undefined {
        if (this.config.disable) return undefined;

        const found = this.#documentAt(sourceFile, position);

        if (found) {
            return found.document instanceof HtmlDocument
                ? renameInfoInHtmlDocument(found.document, found.offset)
                : undefined;
        }

        this.analyzeComponents();

        return renameInfoAtDefinition(sourceFile, position, this.#languageContext);
    }

    public getRenameLocationsAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitRenameLocation[] {
        const info = this.getRenameInfoAtPosition(sourceFile, position);

        if (!info) return [];

        return renameLocationsForTagName(info.fullDisplayName, this.#languageContext);
    }

    public getClosingTagAtPosition(
        sourceFile: SourceFile,
        position: SourceFilePosition,
    ): LitClosingTagInfo | undefined {
        const found = this.#documentAt(sourceFile, position);

        if (!found || !(found.document instanceof HtmlDocument)) return undefined;

        return closingTagAtOffset(found.document, found.offset);
    }

    // Template formatting is not ported; the old analyzer reformatted through the HTML language service.

    public getOutliningSpansInFile(sourceFile: SourceFile): LitOutliningSpan[] {
        if (this.config.disable) return [];

        return parseDocumentsInSourceFile(sourceFile, {
            htmlTags: this.config.htmlTemplateTags,
            cssTags: this.config.cssTemplateTags,
        }).flatMap((document) =>
            document instanceof HtmlDocument ? outliningSpans(document) : [],
        );
    }
}
