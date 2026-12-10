/**
 * @file Converts analyzer editor results into LSP shapes.
 */

import type { LineMap } from "#core/positions";

import type {
    LitCompletion,
    LitDefinition,
    LitOutliningSpan,
    LitQuickInfo,
    LitRenameLocation,
    LitTargetKind,
} from "@goauthentik/lit-analyzer";

import type {
    CompletionItem,
    CompletionItemKind,
    FoldingRange,
    Hover,
    LocationLink,
    TextEdit,
    WorkspaceEdit,
} from "typescript/vscode";

const COMPLETION_KINDS: Record<LitTargetKind, CompletionItemKind> = {
    memberFunctionElement: 2,
    functionElement: 3,
    constructorImplementationElement: 4,
    member: 5,
    variableElement: 6,
    classElement: 7,
    interfaceElement: 8,
    moduleElement: 9,
    memberVariableElement: 10,
    constElement: 12,
    keyword: 14,
    alias: 18,
    enumElement: 20,
    label: 1,
    unknown: 1,
};

const COLOR_KIND: CompletionItemKind = 16;

const IMPORTANCE_ORDER = { high: "0", medium: "1", low: "2" } as const;

export function toCompletionItem(completion: LitCompletion, lineMap: LineMap): CompletionItem {
    const documentation = completion.documentation?.();
    const item: CompletionItem = {
        label: completion.name,
        kind: completion.kindModifiers === "color" ? COLOR_KIND : COMPLETION_KINDS[completion.kind],
        sortText:
            completion.sortText ??
            `${IMPORTANCE_ORDER[completion.importance ?? "medium"]}${completion.name}`,
    };

    if (completion.range) {
        item.textEdit = { range: lineMap.rangeOf(completion.range), newText: completion.insert };
    } else {
        item.insertText = completion.insert;
    }

    if (completion.snippet) item.insertTextFormat = 2;
    if (documentation) item.documentation = { kind: "markdown", value: documentation };

    return item;
}

export function toHover(info: LitQuickInfo, lineMap: LineMap): Hover {
    const sections = [
        info.primaryInfo ? `\`\`\`typescript\n${info.primaryInfo}\n\`\`\`` : undefined,
        info.secondaryInfo,
    ].filter((section) => section !== undefined && section !== "");

    return {
        contents: { kind: "markdown", value: sections.join("\n\n") },
        range: lineMap.rangeOf(info.range),
    };
}

/**
 * Resolves a file name to its document URI and line map.
 */
export type FileResolver = (fileName: string) => { uri: string; lineMap: LineMap } | undefined;

export function toLocationLinks(
    definition: LitDefinition,
    lineMap: LineMap,
    resolve: FileResolver,
): LocationLink[] {
    const originSelectionRange = lineMap.rangeOf(definition.fromRange);

    return definition.targets.flatMap((target) => {
        const file = resolve(target.fileName);

        if (!file) return [];

        const range = file.lineMap.rangeOf(target.range);

        return [
            {
                originSelectionRange,
                targetUri: file.uri,
                targetRange: range,
                targetSelectionRange: range,
            },
        ];
    });
}

export function toWorkspaceEdit(
    locations: readonly LitRenameLocation[],
    newName: string,
    resolve: FileResolver,
): WorkspaceEdit {
    const changes: Record<string, TextEdit[]> = {};

    for (const location of locations) {
        const file = resolve(location.fileName);

        if (!file) continue;

        (changes[file.uri] ??= []).push({
            range: file.lineMap.rangeOf(location.range),
            newText: newName,
        });
    }

    return { changes };
}

/**
 * Spans within one line cannot fold and are dropped.
 */
export function toFoldingRanges(
    spans: readonly LitOutliningSpan[],
    lineMap: LineMap,
): FoldingRange[] {
    return spans.flatMap((span) => {
        const startLine = lineMap.positionAt(span.location.start).line;
        const endLine = lineMap.positionAt(span.location.end).line;

        return endLine > startLine ? [{ startLine, endLine }] : [];
    });
}
