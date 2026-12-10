/**
 * @file Messages between the extension host and the analyzer worker.
 */

import type { LitPluginSettings } from "#core/settings";

import type {
    CodeAction,
    CompletionItem,
    Diagnostic,
    FoldingRange,
    Hover,
    LocationLink,
    Position,
    Range,
    WorkspaceEdit,
} from "typescript/vscode";

export const DIAGNOSTIC_SOURCE = "lit-plugin";

/**
 * Worker methods. Adding a feature is one entry here and one handler in the worker.
 */
export interface WorkerMethods {
    connect: { params: { pipe: string }; result: void };
    configure: { params: { settings: LitPluginSettings }; result: void };
    diagnostics: { params: { uri: string }; result: Diagnostic[] };
    codeActions: { params: { uri: string; range: Range }; result: CodeAction[] };
    /**
     * `null` outside html and css templates.
     */
    completions: { params: { uri: string; position: Position }; result: CompletionItem[] | null };
    hover: { params: { uri: string; position: Position }; result: Hover | null };
    definition: { params: { uri: string; position: Position }; result: LocationLink[] | null };
    prepareRename: {
        params: { uri: string; position: Position };
        result: { range: Range; placeholder: string } | null;
    };
    rename: {
        params: { uri: string; position: Position; newName: string };
        result: WorkspaceEdit | null;
    };
    foldingRanges: { params: { uri: string }; result: FoldingRange[] };
}

export type WorkerMethod = keyof WorkerMethods;

export interface WorkerRequest<M extends WorkerMethod = WorkerMethod> {
    id: number;
    method: M;
    params: WorkerMethods[M]["params"];
}

export type WorkerResponse =
    | { id: number; result: unknown }
    | { id: number; error: { message: string; stack?: string } };

export type WorkerHandlers = {
    [M in WorkerMethod]: (params: WorkerMethods[M]["params"]) => WorkerMethods[M]["result"];
};
