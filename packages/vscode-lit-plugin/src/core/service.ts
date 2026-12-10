/**
 * @file Lit diagnostics and quick fixes for the language server's current snapshot.
 */

import { diagnosticFixes, fixEdits, type SourceFileEdit } from "#core/fixes";
import {
    type FileResolver,
    toCompletionItem,
    toFoldingRanges,
    toHover,
    toLocationLinks,
    toWorkspaceEdit,
} from "#core/language-features";
import { LineMap, rangesIntersect } from "#core/positions";
import { type LitPluginSettings, mergeSettings } from "#core/settings";
import { DIAGNOSTIC_SOURCE } from "#protocol";

import {
    LitAnalyzer,
    type LitAnalyzerUserConfig,
    type LitDiagnostic,
    readPluginConfig,
} from "@goauthentik/lit-analyzer";

import type { SourceFile } from "typescript/ast";
import {
    documentURIToFileName,
    fileNameToDocumentURI,
    type Project,
    type ProjectId,
    type Snapshot,
} from "typescript/sync";
import type {
    CodeAction,
    CompletionItem,
    Diagnostic,
    FoldingRange,
    Hover,
    LocationLink,
    Position,
    Range,
    TextEdit,
    WorkspaceEdit,
} from "typescript/vscode";

export interface ProvidedSnapshot {
    snapshot: Snapshot;
    /**
     * Whether any project differs from `base`; always true without a base.
     */
    changed: boolean;
}

/**
 * Takes the latest snapshot, relative to `base` when given. The service owns
 * and disposes what it returns.
 */
export type SnapshotProvider = (base: Snapshot | undefined) => ProvidedSnapshot;

interface LocatedFile {
    uri: string;
    project: Project;
    analyzer: LitAnalyzer;
    sourceFile: SourceFile;
    lineMap: LineMap;
}

interface AnalyzedFile extends LocatedFile {
    entries: { lit: LitDiagnostic; lsp: Diagnostic }[];
}

/**
 * Maps the analyzer onto LSP shapes. One analyzer is kept per project and
 * updated to each new snapshot's program.
 */
export class LitLanguageService implements Disposable {
    protected readonly snapshotProvider: SnapshotProvider;
    protected settings: LitPluginSettings;

    #snapshot: Snapshot | undefined;
    #analyzers = new Map<ProjectId, { analyzer: LitAnalyzer; configKey: string }>();

    public constructor(snapshotProvider: SnapshotProvider, settings: LitPluginSettings = {}) {
        this.snapshotProvider = snapshotProvider;
        this.settings = settings;
    }

    public configure(settings: LitPluginSettings): void {
        this.settings = settings;
        this.#analyzers.clear();
    }

    public getDiagnostics(uri: string): Diagnostic[] {
        return this.#analyze(uri)?.entries.map(({ lsp }) => lsp) ?? [];
    }

    public getCodeActions(uri: string, range: Range): CodeAction[] {
        const analyzed = this.#analyze(uri);

        if (!analyzed) return [];

        const actions: CodeAction[] = [];

        for (const { lit, lsp } of analyzed.entries) {
            if (!rangesIntersect(lsp.range, range)) continue;

            for (const fix of diagnosticFixes(lit)) {
                const edits = fixEdits(fix, lit);

                if (edits.length === 0) continue;

                actions.push({
                    title: fix.message,
                    kind: "quickfix",
                    diagnostics: [lsp],
                    edit: { changes: toWorkspaceChanges(edits, analyzed) },
                });
            }
        }

        return actions;
    }

    #currentSnapshot(): Snapshot {
        const current = this.#snapshot?.isDisposed() === false ? this.#snapshot : undefined;
        const { snapshot, changed } = this.snapshotProvider(current);

        if (current && !changed) {
            if (snapshot !== current) snapshot.dispose();

            return current;
        }

        this.#updateAnalyzers(snapshot);

        // Analyzers have moved to the new programs, so the old snapshot can go.
        if (current && current !== snapshot) current.dispose();

        this.#snapshot = snapshot;

        return snapshot;
    }

    #projectFor(snapshot: Snapshot, uri: string, fileName: string): Project | undefined {
        const project = snapshot.getDefaultProjectForFile({ uri });

        if (project?.program.getSourceFile(fileName)) return project;

        return snapshot
            .getProjects()
            .find((candidate) => candidate.program.getSourceFile(fileName));
    }

    /**
     * Move each analyzer to its project's program in `snapshot`, keeping its analysis.
     */
    #updateAnalyzers(snapshot: Snapshot): void {
        for (const [id, entry] of this.#analyzers) {
            const project = snapshot.getProject(id);

            if (!project || this.#configKey(project) !== entry.configKey) {
                this.#analyzers.delete(id);
                continue;
            }

            entry.analyzer.update({ program: project.program, checker: project.checker });
        }
    }

    #configFor(project: Project): LitAnalyzerUserConfig {
        return mergeSettings(
            readPluginConfig(project.program),
            this.settings,
            project.currentDirectory,
        );
    }

    #configKey(project: Project): string {
        return JSON.stringify(this.#configFor(project));
    }

    #analyzerFor(project: Project): LitAnalyzer {
        let entry = this.#analyzers.get(project.id);

        if (!entry) {
            const config = this.#configFor(project);

            entry = {
                analyzer: new LitAnalyzer({
                    program: project.program,
                    checker: project.checker,
                    config,
                }),
                configKey: JSON.stringify(config),
            };
            this.#analyzers.set(project.id, entry);
        }

        return entry.analyzer;
    }

    #locate(uri: string): LocatedFile | undefined {
        if (this.settings.disable) return undefined;

        const fileName = documentURIToFileName(uri);
        const snapshot = this.#currentSnapshot();
        const project = this.#projectFor(snapshot, uri, fileName);
        const sourceFile = project?.program.getSourceFile(fileName);

        if (!project || !sourceFile) return undefined;

        return {
            uri,
            project,
            analyzer: this.#analyzerFor(project),
            sourceFile,
            lineMap: new LineMap(sourceFile.text),
        };
    }

    #analyze(uri: string): AnalyzedFile | undefined {
        const located = this.#locate(uri);

        if (!located) return undefined;

        const { analyzer, sourceFile, lineMap } = located;
        const showSuggestions = !analyzer.config.dontShowSuggestions;

        const entries = analyzer.getDiagnosticsInFile(sourceFile).map((lit) => ({
            lit,
            lsp: toLspDiagnostic(lit, lineMap, showSuggestions),
        }));

        return { ...located, entries };
    }

    #resolver({ uri, project, sourceFile, lineMap }: LocatedFile): FileResolver {
        return (fileName) => {
            if (fileName === sourceFile.fileName) return { uri, lineMap };

            const file = project.program.getSourceFile(fileName);

            return file
                ? { uri: fileNameToDocumentURI(fileName), lineMap: new LineMap(file.text) }
                : undefined;
        };
    }

    /**
     * Completions inside an html or css template; `null` elsewhere.
     */
    public getCompletions(uri: string, position: Position): CompletionItem[] | null {
        const located = this.#locate(uri);

        if (!located) return null;

        const { analyzer, sourceFile, lineMap } = located;
        const completions = analyzer.getCompletionsAtPosition(
            sourceFile,
            lineMap.offsetAt(position),
        );

        return completions?.map((completion) => toCompletionItem(completion, lineMap)) ?? null;
    }

    public getHover(uri: string, position: Position): Hover | null {
        const located = this.#locate(uri);

        if (!located) return null;

        const { analyzer, sourceFile, lineMap } = located;
        const info = analyzer.getQuickInfoAtPosition(sourceFile, lineMap.offsetAt(position));

        return info ? toHover(info, lineMap) : null;
    }

    public getDefinition(uri: string, position: Position): LocationLink[] | null {
        const located = this.#locate(uri);

        if (!located) return null;

        const { analyzer, sourceFile, lineMap } = located;
        const definition = analyzer.getDefinitionAtPosition(sourceFile, lineMap.offsetAt(position));

        if (!definition) return null;

        const links = toLocationLinks(definition, lineMap, this.#resolver(located));

        return links.length > 0 ? links : null;
    }

    public prepareRename(
        uri: string,
        position: Position,
    ): { range: Range; placeholder: string } | null {
        const located = this.#locate(uri);

        if (!located) return null;

        const { analyzer, sourceFile, lineMap } = located;
        const info = analyzer.getRenameInfoAtPosition(sourceFile, lineMap.offsetAt(position));

        return info ? { range: lineMap.rangeOf(info.range), placeholder: info.displayName } : null;
    }

    public rename(uri: string, position: Position, newName: string): WorkspaceEdit | null {
        const located = this.#locate(uri);

        if (!located) return null;

        const { analyzer, sourceFile, lineMap } = located;
        const locations = analyzer.getRenameLocationsAtPosition(
            sourceFile,
            lineMap.offsetAt(position),
        );

        return locations.length > 0
            ? toWorkspaceEdit(locations, newName, this.#resolver(located))
            : null;
    }

    public getFoldingRanges(uri: string): FoldingRange[] {
        const located = this.#locate(uri);

        if (!located) return [];

        return toFoldingRanges(
            located.analyzer.getOutliningSpansInFile(located.sourceFile),
            located.lineMap,
        );
    }

    public [Symbol.dispose](): void {
        this.#analyzers.clear();

        if (this.#snapshot && !this.#snapshot.isDisposed()) this.#snapshot.dispose();

        this.#snapshot = undefined;
    }
}

export function toLspDiagnostic(
    diagnostic: LitDiagnostic,
    lineMap: LineMap,
    showSuggestions = true,
): Diagnostic {
    const message =
        showSuggestions && diagnostic.suggestion
            ? `${diagnostic.message}\n\n${diagnostic.suggestion}`
            : diagnostic.message;

    return {
        range: lineMap.rangeOf(diagnostic.location),
        severity: diagnostic.severity === "error" ? 1 : 2,
        code: diagnostic.source,
        source: DIAGNOSTIC_SOURCE,
        message,
    };
}

function toWorkspaceChanges(
    edits: readonly SourceFileEdit[],
    analyzed: AnalyzedFile,
): Record<string, TextEdit[]> {
    const changes: Record<string, TextEdit[]> = {};
    const { fileName } = analyzed.sourceFile;
    const lineMaps = new Map<string, LineMap>([[fileName, analyzed.lineMap]]);

    for (const edit of edits) {
        let lineMap = lineMaps.get(edit.file.fileName);

        if (!lineMap) {
            lineMap = new LineMap(edit.file.text);
            lineMaps.set(edit.file.fileName, lineMap);
        }

        const uri =
            edit.file.fileName === fileName
                ? analyzed.uri
                : fileNameToDocumentURI(edit.file.fileName);

        (changes[uri] ??= []).push({ range: lineMap.rangeOf(edit), newText: edit.newText });
    }

    return changes;
}
