/**
 * @file Output formats for CLI diagnostics: code frames, a list, or markdown tables.
 */

import { relative } from "node:path";
import { styleText } from "node:util";

import type { LitDiagnostic } from "#types/diagnostic";

import type { SourceFile } from "typescript/ast";

export type FormatterFormat = "code" | "list" | "markdown";

export const FORMATS: readonly FormatterFormat[] = ["code", "list", "markdown"];

export interface AnalysisStats {
    diagnostics: number;
    errors: number;
    warnings: number;
    filesWithProblems: number;
    totalFiles: number;
}

type StyleFormat = Parameters<typeof styleText>[0];

export interface FormatContext {
    cwd: string;
    color: boolean;
}

export interface DiagnosticFormatter {
    report(stats: AnalysisStats): string | undefined;
    diagnosticTextForFile(
        file: SourceFile,
        diagnostics: readonly LitDiagnostic[],
    ): string | undefined;
}

function plural(count: number, text: string): string {
    return `${count} ${text}${count === 1 ? "" : "s"}`;
}

function createStyler({ color }: FormatContext) {
    return (format: StyleFormat, text: string): string =>
        color ? styleText(format, text, { validateStream: false }) : text;
}

function generalReport(stats: AnalysisStats, context: FormatContext): string {
    const style = createStyler(context);

    if (stats.diagnostics === 0) {
        return `\n${style("green", `  ✓ Found 0 problems in ${plural(stats.totalFiles, "file")}`)}`;
    }

    const message = `  ✖ ${plural(stats.diagnostics, "problem")} in ${plural(stats.filesWithProblems, "file")} (${plural(stats.errors, "error")}, ${plural(stats.warnings, "warning")})`;

    return `\n${style(stats.errors > 0 ? "red" : "yellow", message)}`;
}

function lineEndOf(file: SourceFile, position: number): number {
    const end = file.text.indexOf("\n", position);

    return end === -1 ? file.text.length : end;
}

export class CodeDiagnosticFormatter implements DiagnosticFormatter {
    protected context: FormatContext;

    public constructor(context: FormatContext) {
        this.context = context;
    }

    public report(stats: AnalysisStats): string {
        return generalReport(stats, this.context);
    }

    public diagnosticTextForFile(
        file: SourceFile,
        diagnostics: readonly LitDiagnostic[],
    ): string | undefined {
        if (diagnostics.length === 0) return undefined;

        const style = createStyler(this.context);
        const blocks = diagnostics.map((diagnostic) => this.#block(file, diagnostic)).join("\n");

        return `\n${style("underline", relative(this.context.cwd, file.fileName))}\n${blocks}`;
    }

    #block(file: SourceFile, diagnostic: LitDiagnostic): string {
        const MAX_LINE_WIDTH = 50;
        const MIN_MESSAGE_PADDING = 10;
        const style = createStyler(this.context);
        const { start, end } = diagnostic.location;
        const { line } = file.getLineAndCharacterOfPosition(start);

        let range = {
            start: file.getPositionOfLineAndCharacter(line, 0),
            end: lineEndOf(file, start),
        };

        // Center long lines on the diagnostic.
        if (range.end - range.start > MAX_LINE_WIDTH) {
            const padding = Math.max(
                MIN_MESSAGE_PADDING,
                Math.round((MAX_LINE_WIDTH - (end - start)) / 2),
            );

            range = {
                start: Math.max(range.start, start - padding),
                end: Math.min(range.end, end + padding),
            };
        }

        const lineText = file.text.slice(range.start, range.end);
        const markStart = Math.max(0, start - range.start);
        const markEnd = Math.min(lineText.length, end - range.start);
        const highlight = diagnostic.severity === "error" ? "bgRedBright" : "bgYellow";
        const marked =
            `${lineText.slice(0, markStart)}${style(["bold", "black", highlight], lineText.slice(markStart, markEnd))}${lineText.slice(markEnd)}`.replace(
                /^\s*/,
                " ",
            );

        return `\n${[
            style(
                "bold",
                `${diagnostic.message}${diagnostic.fixMessage ? ` ${diagnostic.fixMessage}` : ""}`,
            ),
            `${style("gray", `${line + 1}:`)} ${marked}`,
            style("gray", diagnostic.source),
        ]
            .map((text) => `    ${text}`)
            .join("\n")}\n`;
    }
}

function textPad(text: string, width: number, dir: "left" | "right" = "left"): string {
    const padding = " ".repeat(Math.max(0, width - text.length));

    return dir === "left" ? `${padding}${text}` : `${text}${padding}`;
}

export class ListDiagnosticFormatter implements DiagnosticFormatter {
    protected context: FormatContext;

    public constructor(context: FormatContext) {
        this.context = context;
    }

    public report(stats: AnalysisStats): string {
        return generalReport(stats, this.context);
    }

    public diagnosticTextForFile(
        file: SourceFile,
        diagnostics: readonly LitDiagnostic[],
    ): string | undefined {
        if (diagnostics.length === 0) return undefined;

        const style = createStyler(this.context);
        const lines = diagnostics.map((diagnostic) => {
            const { line, character } = file.getLineAndCharacterOfPosition(
                diagnostic.location.start,
            );
            const severity =
                diagnostic.severity === "warning"
                    ? style("yellow", textPad("warning", 7, "right"))
                    : style("red", textPad("error", 7, "right"));

            return `${textPad(`${line + 1}`, 5)}:${textPad(`${character}`, 4, "right")} ${severity} ${diagnostic.message}  ${style("gray", diagnostic.source)}`;
        });

        return `\n${style("underline", relative(this.context.cwd, file.fileName))}\n${lines.join("\n")}`;
    }
}

function escapeTableCell(text: string): string {
    return (
        text
            .replace(/\n/g, "<br />")
            // Keep "@property" from mentioning users on GitHub.
            .replace(/(@\S+)/g, "`$1`")
            .replace(/([|<>])/g, "\\$1")
    );
}

export function markdownTable(rows: readonly (readonly string[])[]): string {
    const MIN_CELL_WIDTH = 3;
    const MAX_CELL_WIDTH = 50;
    const CELL_PADDING = 1;
    const [header = [], ...body] = rows;
    const columnCount = Math.max(...rows.map((row) => row.length));
    // Drop columns that are empty in every body row, except the first.
    const keep = Array.from(
        { length: columnCount },
        (_, i) => i === 0 || body.some((row) => (row[i] ?? "").length > 0),
    );
    const cells = rows.map((row) => row.filter((_, i) => keep[i]).map(escapeTableCell));
    const widths = (cells[0] ?? []).map((_, i) =>
        Math.min(
            MAX_CELL_WIDTH,
            Math.max(MIN_CELL_WIDTH, ...cells.map((row) => (row[i] ?? "").length)) +
                CELL_PADDING * 2,
        ),
    );
    const fill = (text: string, width: number) =>
        " ".repeat(CELL_PADDING) +
        text +
        " ".repeat(Math.max(1, width - text.length - CELL_PADDING));
    const toRow = (row: readonly string[]) =>
        `|${row.map((cell, i) => fill(cell, widths[i] ?? 0)).join("|")}|`;

    return `\n${toRow(cells[0] ?? header)}\n|${widths.map((width) => "-".repeat(width)).join("|")}|\n${cells.slice(1).map(toRow).join("\n")}\n`;
}

export class MarkdownDiagnosticFormatter implements DiagnosticFormatter {
    protected context: FormatContext;

    public constructor(context: FormatContext) {
        this.context = context;
    }

    public report(stats: AnalysisStats): string {
        return `\n## Summary\n${markdownTable([
            ["Files analyzed", "Files with problems", "Problems", "Errors", "Warnings"],
            [
                stats.totalFiles,
                stats.filesWithProblems,
                stats.diagnostics,
                stats.errors,
                stats.warnings,
            ].map(String),
        ])}`;
    }

    public diagnosticTextForFile(
        file: SourceFile,
        diagnostics: readonly LitDiagnostic[],
    ): string | undefined {
        if (diagnostics.length === 0) return undefined;

        const rows = diagnostics.map((diagnostic) => {
            const { line, character } = file.getLineAndCharacterOfPosition(
                diagnostic.location.start,
            );

            return [
                String(line + 1),
                String(character + 1),
                diagnostic.severity === "error" ? "`error`" : "warning",
                diagnostic.source,
                diagnostic.message,
            ];
        });

        return `\n## ${relative(this.context.cwd, file.fileName)}\n${markdownTable([["Line", "Column", "Type", "Rule", "Message"], ...rows])}`;
    }
}

export function createFormatter(
    format: FormatterFormat,
    context: FormatContext,
): DiagnosticFormatter {
    switch (format) {
        case "list":
            return new ListDiagnosticFormatter(context);
        case "markdown":
            return new MarkdownDiagnosticFormatter(context);
        case "code":
            return new CodeDiagnosticFormatter(context);
    }
}
