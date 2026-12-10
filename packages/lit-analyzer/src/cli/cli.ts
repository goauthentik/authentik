/**
 * @file The `lit-analyzer` command.
 */

import { appendFileSync, existsSync, globSync, statSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { parseArgs } from "node:util";

import { LitAnalyzer } from "#analyzer";
import { type AnalysisStats, createFormatter, FORMATS, type FormatterFormat } from "#cli/format";
import { readPluginConfig } from "#cli/tsconfig-plugin";
import {
    ALL_RULE_IDS,
    isRuleId,
    type LitAnalyzerRules,
    type LitAnalyzerRuleSeverity,
    type LitAnalyzerUserConfig,
} from "#config";
import type { LitDiagnostic } from "#types/diagnostic";

import { AnalyzerSession } from "@goauthentik/web-component-analyzer";

import type { Project } from "typescript/sync";

const DEFAULT_GLOB = "src/**/*.{js,jsx,ts,tsx}";
const DIRECTORY_GLOB = "**/*.{js,jsx,ts,tsx}";

export interface LitAnalyzerCliConfig {
    help: boolean;
    debug: boolean;
    noColor: boolean;
    quiet: boolean;
    failFast: boolean;
    strict?: boolean;
    maxWarnings: number;
    format: FormatterFormat;
    outFile?: string;
    project?: string;
    maxProjectImportDepth?: number;
    maxNodeModuleImportDepth?: number;
    rules: LitAnalyzerRules;
}

export interface CliIO {
    cwd: string;
    stdout: (text: string) => void;
    stderr: (text: string) => void;
    color: boolean;
}

const RULE_PREFIX = "--rules.";

const SEVERITIES: Record<string, LitAnalyzerRuleSeverity> = {
    "on": "on",
    "off": "off",
    "warn": "warn",
    "warning": "warning",
    "error": "error",
    "true": true,
    "false": false,
    "0": 0,
    "1": 1,
    "2": 2,
};

function camelToDashCase(text: string): string {
    return text.replace(/[A-Z]/g, (char) => `-${char.toLowerCase()}`);
}

function parseSeverity(ruleId: string, value: string | undefined): LitAnalyzerRuleSeverity {
    const severity = value === undefined ? undefined : SEVERITIES[value];

    if (severity === undefined) throw new Error(`Invalid severity for rule '${ruleId}': ${value}`);

    return severity;
}

/**
 * Pulls `--rules.<id> <severity>` and `--rules.<id>=<severity>` out of `argv`,
 * which parseArgs cannot express.
 */
function extractRules(argv: readonly string[]): { rules: LitAnalyzerRules; rest: string[] } {
    const rules: LitAnalyzerRules = {};
    const rest: string[] = [];

    for (let i = 0; i < argv.length; i++) {
        const arg = argv[i]!;

        if (!arg.startsWith(RULE_PREFIX)) {
            rest.push(arg);
            continue;
        }

        const [rawName = "", inlineValue] = arg.slice(RULE_PREFIX.length).split("=", 2);
        const ruleId = camelToDashCase(rawName);
        const value = inlineValue ?? argv[++i];

        if (!isRuleId(ruleId)) throw new Error(`Unknown rule '${rawName}'`);

        rules[ruleId] = parseSeverity(ruleId, value);
    }

    return { rules, rest };
}

function parseNumber(name: string, value: string | undefined): number | undefined {
    if (value === undefined) return undefined;

    const number = Number(value);

    if (Number.isNaN(number)) throw new Error(`--${name} expects a number, got '${value}'`);

    return number;
}

export function parseCliArguments(argv: readonly string[]): {
    config: LitAnalyzerCliConfig;
    globs: string[];
} {
    const { rules, rest } = extractRules(argv);
    const { values, positionals } = parseArgs({
        args: rest,
        allowPositionals: true,
        allowNegative: true,
        options: {
            help: { type: "boolean", short: "h" },
            debug: { type: "boolean" },
            noColor: { type: "boolean" },
            quiet: { type: "boolean" },
            failFast: { type: "boolean" },
            strict: { type: "boolean" },
            maxWarnings: { type: "string" },
            format: { type: "string" },
            outFile: { type: "string" },
            project: { type: "string", short: "p" },
            maxProjectImportDepth: { type: "string" },
            maxNodeModuleImportDepth: { type: "string" },
        },
    });

    const format = (values.format ?? "code") as FormatterFormat;

    if (!FORMATS.includes(format)) throw new Error(`Unknown format: '${format}'`);

    return {
        globs: positionals.length > 0 ? positionals : [DEFAULT_GLOB],
        config: {
            help: values.help ?? false,
            debug: values.debug ?? false,
            noColor: values.noColor ?? false,
            quiet: values.quiet ?? false,
            failFast: values.failFast ?? false,
            strict: values.strict,
            maxWarnings: parseNumber("maxWarnings", values.maxWarnings) ?? -1,
            format,
            outFile: values.outFile,
            project: values.project,
            maxProjectImportDepth: parseNumber(
                "maxProjectImportDepth",
                values.maxProjectImportDepth,
            ),
            maxNodeModuleImportDepth: parseNumber(
                "maxNodeModuleImportDepth",
                values.maxNodeModuleImportDepth,
            ),
            rules,
        },
    };
}

export const HELP_TEXT = `
  Usage
    lit-analyzer [<file|directory|glob>]

  Options
    --help                Print this message.
    --project, -p FILE    The tsconfig.json to load. Defaults to the nearest one.
    --format FORMAT       Specify output format. The possible options are:
                            o code                Highlight problems in the code (default)
                            o list                Short and precise list of problems
                            o markdown            Markdown format
    --noColor             Print results without color
    --outFile FILE        Emit all output to a single file
    --maxWarnings NUMBER  Fail only when the number of warnings is larger than this number
    --quiet               Report only errors and not warnings
    --failFast            Exit the process right after the first problem has been found
    --strict              Enable strict mode. This change the default ruleset.
    --rules.___ SEVERITY  Enable or disable a rule (example: --rules.no-unknown-tag-name off).
                          Severity can be: "off" | "warn" | "error". The possible rules are:
                          ${ALL_RULE_IDS.map((ruleId) => `o  ${ruleId}`).join("\n                          ")}

  Examples
    lit-analyzer src
    lit-analyzer "src/**/*.{js,ts}"
    lit-analyzer my-element.js
`;

function expandGlobs(globs: readonly string[], cwd: string): string[] {
    const files = new Set<string>();

    for (const glob of globs) {
        const absolute = resolve(cwd, glob);
        const isDirectory = existsSync(absolute) && statSync(absolute).isDirectory();
        const pattern = isDirectory ? join(glob, DIRECTORY_GLOB) : glob;

        for (const match of globSync(pattern, {
            cwd,
            exclude: (name) => name === "node_modules",
        })) {
            files.add(isAbsolute(match) ? match : resolve(cwd, match));
        }
    }

    return [...files].sort();
}

/**
 * The nearest `tsconfig.json` at or above `directory`.
 */
export function findTsConfig(directory: string): string | undefined {
    for (let current = directory; ; current = dirname(current)) {
        const candidate = join(current, "tsconfig.json");

        if (existsSync(candidate)) return candidate;
        if (dirname(current) === current) return undefined;
    }
}

function isSuccessful(stats: AnalysisStats, config: LitAnalyzerCliConfig): boolean {
    if (stats.errors > 0) return false;

    return config.maxWarnings === -1 || stats.warnings <= config.maxWarnings;
}

function analyzerConfig(
    project: Project,
    cli: LitAnalyzerCliConfig,
    cwd: string,
): LitAnalyzerUserConfig {
    const fromTsConfig = readPluginConfig(project.program) ?? {};

    return {
        ...fromTsConfig,
        cwd,
        ...(cli.strict !== undefined && { strict: cli.strict }),
        ...(cli.maxProjectImportDepth !== undefined && {
            maxProjectImportDepth: cli.maxProjectImportDepth,
        }),
        ...(cli.maxNodeModuleImportDepth !== undefined && {
            maxNodeModuleImportDepth: cli.maxNodeModuleImportDepth,
        }),
        rules: { ...fromTsConfig.rules, ...cli.rules },
    };
}

/**
 * Runs the command and returns the process exit code.
 */
export function cli(argv: readonly string[], io: CliIO): number {
    let parsed: ReturnType<typeof parseCliArguments>;

    try {
        parsed = parseCliArguments(argv);
    } catch (error) {
        io.stderr(`${error instanceof Error ? error.message : String(error)}\n${HELP_TEXT}`);

        return 2;
    }

    const { config, globs } = parsed;

    if (config.help) {
        io.stdout(HELP_TEXT);

        return 0;
    }

    const print = config.outFile
        ? (text: string) => appendFileSync(config.outFile!, `${text}\n`)
        : io.stdout;

    if (config.outFile) writeFileSync(config.outFile, "");

    const files = expandGlobs(globs, io.cwd);

    if (files.length === 0) {
        io.stdout(`\n  ✖ Couldn't find any files to analyze`);

        return 1;
    }

    const tsconfig = config.project ? resolve(io.cwd, config.project) : findTsConfig(io.cwd);

    if (!tsconfig) {
        io.stderr("Couldn't find a tsconfig.json; pass one with --project.");

        return 2;
    }

    io.stdout(`Analyzing ${files.length} file${files.length === 1 ? "" : "s"}...`);

    const formatter = createFormatter(config.format, {
        cwd: io.cwd,
        color: io.color && !config.noColor,
    });
    const stats: AnalysisStats = {
        errors: 0,
        warnings: 0,
        filesWithProblems: 0,
        totalFiles: 0,
        diagnostics: 0,
    };

    using session = new AnalyzerSession({ cwd: dirname(tsconfig), projects: [tsconfig] });

    const analyzers = new Map<Project, LitAnalyzer>();
    const skipped: string[] = [];

    for (const fileName of files) {
        const project = session.projectFor(fileName);
        const sourceFile = project?.program.getSourceFile(fileName);

        if (!project || !sourceFile) {
            skipped.push(fileName);
            continue;
        }

        let analyzer = analyzers.get(project);

        if (!analyzer) {
            analyzer = new LitAnalyzer({
                program: project.program,
                checker: project.checker,
                config: analyzerConfig(project, config, io.cwd),
            });
            analyzers.set(project, analyzer);
        }

        const start = performance.now();
        let diagnostics: LitDiagnostic[] = analyzer.getDiagnosticsInFile(sourceFile);

        if (config.debug) {
            io.stderr(`${fileName}: ${Math.round(performance.now() - start)}ms`);
        }

        if (config.quiet) diagnostics = diagnostics.filter((d) => d.severity === "error");

        const text = formatter.diagnosticTextForFile(sourceFile, diagnostics);

        if (text !== undefined) print(text);

        stats.totalFiles += 1;
        stats.diagnostics += diagnostics.length;

        if (diagnostics.length === 0) continue;

        stats.filesWithProblems += 1;
        stats.errors += diagnostics.filter((d) => d.severity === "error").length;
        stats.warnings += diagnostics.filter((d) => d.severity === "warning").length;

        if (config.failFast && !isSuccessful(stats, config)) break;
    }

    if (skipped.length > 0) {
        io.stderr(
            `Skipped ${skipped.length} file${skipped.length === 1 ? "" : "s"} outside ${tsconfig}.`,
        );
    }

    const report = formatter.report(stats);

    if (report !== undefined) print(report);

    return isSuccessful(stats, config) ? 0 : 1;
}
