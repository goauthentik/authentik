/**
 * @file Public analysis entry points.
 */

import {
    type AnalyzerCache,
    type AnalyzerContext,
    type AnalyzerFlavor,
    createContext,
} from "#analyze/context";
import { analyzeComponentDeclaration, discoverDeclarations } from "#analyze/stages/declaration";
import { discoverDefinitions } from "#analyze/stages/definitions";
import { discoverGlobalFeatures } from "#analyze/stages/features";
import { customElementFlavor } from "#flavors/custom-element/index";
import { jsDocFlavor } from "#flavors/js-doc/index";
import { litElementFlavor } from "#flavors/lit-element/index";
import { AnalyzerSession } from "#host/session";
import {
    ALL_COMPONENT_FEATURES,
    type AnalyzerConfig,
    type AnalyzerResult,
    type ComponentDeclaration,
    type ComponentFeatures,
} from "#model";
import { resolveSymbolDeclarations } from "#util/ast";

import type { SourceFile } from "typescript/ast";
import { isInterfaceDeclaration } from "typescript/ast/is";
import { type Checker, type Program, type RawCompilerOptions, SymbolFlags } from "typescript/sync";

export const DEFAULT_FLAVORS: readonly AnalyzerFlavor[] = [
    litElementFlavor,
    customElementFlavor,
    jsDocFlavor,
];

export interface AnalyzerOptions {
    program: Program;
    checker: Checker;
    config?: AnalyzerConfig;
    flavors?: readonly AnalyzerFlavor[];
    /**
     * Reuse analysis across programs, such as successive snapshots of one project.
     * Defaults to a cache that lives as long as `program`.
     */
    cache?: AnalyzerCache;
}

/**
 * Analyze the components defined in a source file.
 */
export function analyzeSourceFile(
    sourceFile: SourceFile,
    options: AnalyzerOptions,
): AnalyzerResult {
    const context = createContext({ ...options, flavors: options.flavors ?? DEFAULT_FLAVORS });

    return {
        sourceFile,
        componentDefinitions: discoverDefinitions(sourceFile, context, (nodes) =>
            analyzeComponentDeclaration(nodes, context),
        ),
        globalFeatures: context.config.analyzeGlobalFeatures
            ? getGlobalFeatures(sourceFile, context)
            : undefined,
        declarations: context.config.analyzeAllDeclarations
            ? discoverDeclarations(sourceFile, context)
            : undefined,
    };
}

function getGlobalFeatures(sourceFile: SourceFile, context: AnalyzerContext): ComponentFeatures {
    let features = context.cache.globalFeatures.get(sourceFile);

    if (!features) {
        features = discoverGlobalFeatures(sourceFile, context);
        context.cache.globalFeatures.set(sourceFile, features);
    }

    return features;
}

/**
 * Analyze the `HTMLElement` interface from `lib.dom.d.ts`.
 */
export function analyzeHTMLElement({
    program,
    checker,
    cache,
}: Pick<AnalyzerOptions, "program" | "checker" | "cache">): ComponentDeclaration | undefined {
    const symbol = checker.resolveName("HTMLElement", SymbolFlags.Interface, undefined, false);
    const node = symbol
        ? resolveSymbolDeclarations(symbol).find(
              (declaration) =>
                  isInterfaceDeclaration(declaration) &&
                  declaration.getSourceFile().fileName.endsWith("lib.dom.d.ts"),
          )
        : undefined;

    if (!node) return undefined;

    const context = createContext({
        program,
        checker,
        flavors: [customElementFlavor],
        config: { analyzeDefaultLib: true, features: ALL_COMPONENT_FEATURES },
        cache,
    });

    return analyzeComponentDeclaration([node], context);
}

export interface VirtualSourceFile {
    fileName: string;
    text: string;
    /**
     * Include the file in `results`. Defaults to `true`.
     */
    analyze?: boolean;
}

export interface AnalyzeTextOptions {
    config?: AnalyzerConfig;
    flavors?: readonly AnalyzerFlavor[];
    /**
     * Directory virtual files live in; modules resolve from its `node_modules`.
     */
    cwd?: string;
    compilerOptions?: RawCompilerOptions;
}

export interface AnalyzeTextResult extends Disposable {
    results: AnalyzerResult[];
    program: Program;
    checker: Checker;
    /**
     * Owns the program; dispose it when done.
     */
    session: AnalyzerSession;
}

/**
 * Analyze in-memory source text. A bare string becomes `virtual.ts`.
 */
export function analyzeText(
    input: string | VirtualSourceFile | readonly VirtualSourceFile[],
    options: AnalyzeTextOptions = {},
): AnalyzeTextResult {
    const files: readonly VirtualSourceFile[] =
        typeof input === "string"
            ? [{ fileName: "virtual.ts", text: input }]
            : Array.isArray(input)
              ? input
              : [input as VirtualSourceFile];

    const session = new AnalyzerSession({
        cwd: options.cwd,
        files: Object.fromEntries(files.map((file) => [file.fileName, file.text])),
        compilerOptions: options.compilerOptions,
    });

    try {
        const [first] = files;
        const entry = first && session.sourceFile(first.fileName);

        if (!entry) throw new Error("analyzeText: no source files were loaded");

        const { program, checker } = entry;
        const results = files
            .filter((file) => file.analyze !== false)
            .flatMap((file) => {
                const sourceFile = session.sourceFile(file.fileName)?.sourceFile;

                return sourceFile
                    ? [
                          analyzeSourceFile(sourceFile, {
                              program,
                              checker,
                              config: options.config,
                              flavors: options.flavors,
                          }),
                      ]
                    : [];
            });

        return {
            results,
            program,
            checker,
            session,
            [Symbol.dispose]: () => session[Symbol.dispose](),
        };
    } catch (error) {
        session[Symbol.dispose]();
        throw error;
    }
}
