/**
 * @file What editor features read from the analyzer.
 */

import type { LitAnalyzerConfig } from "#config";
import type { DefinitionStore } from "#store/definition-store";
import type { HtmlStore } from "#store/html-store";

import type { Checker, Program } from "typescript/sync";

export interface LanguageContext {
    program: Program;
    checker: Checker;
    config: LitAnalyzerConfig;
    htmlStore: HtmlStore;
    definitionStore: DefinitionStore;
}
