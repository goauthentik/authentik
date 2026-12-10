/**
 * @file VS Code entry: wires lit diagnostics, quick fixes and template editor features into the
 *   TypeScript 7 language server.
 */

import { WorkerClient } from "#client";
import { CONFIGURATION_SECTION, manifestRuleIds, readSettings } from "#configuration";
import { DiagnosticMerger } from "#diagnostic-merger";
import { DIAGNOSTIC_SOURCE, type WorkerMethod, type WorkerMethods } from "#protocol";
import { isSupportedVersion } from "#version";

import type { ExtensionAPI, Position, TypeScriptSDK } from "typescript/vscode";
import * as vscode from "vscode";

export const TYPESCRIPT_EXTENSION_IDS = [
    "typescriptteam.vscode-typescript",
    "typescriptteam.vscode-typescript-nightly",
    "typescriptteam.native-preview",
] as const;

const CONNECT_ATTEMPTS = 3;
const REQUEST_TIMEOUT_MS = 10_000;

async function findTypeScriptAPI(): Promise<{ id: string; api: ExtensionAPI } | undefined> {
    for (const id of TYPESCRIPT_EXTENSION_IDS) {
        const extension = vscode.extensions.getExtension(id);

        if (!extension) continue;

        const api = (await extension.activate()) as ExtensionAPI | undefined;

        if (typeof api?.onLanguageServerInitialized === "function") return { id, api };
    }

    return undefined;
}

function withTimeout<T>(promise: Promise<T>, fallback: T): Promise<T> {
    let timer: NodeJS.Timeout | undefined;

    return Promise.race([
        promise.finally(() => clearTimeout(timer)),
        new Promise<T>((resolve) => {
            timer = setTimeout(() => resolve(fallback), REQUEST_TIMEOUT_MS);
        }),
    ]);
}

export async function activate(context: vscode.ExtensionContext): Promise<void> {
    const output = vscode.window.createOutputChannel("Lit Analyzer", { log: true });

    context.subscriptions.push(output);

    const found = await findTypeScriptAPI();

    if (!found) {
        output.warn(
            `No TypeScript 7 extension found (${TYPESCRIPT_EXTENSION_IDS.join(", ")}). Lit diagnostics are off.`,
        );

        return;
    }

    const ruleIds = manifestRuleIds(context.extension.packageJSON);
    const workerPath = context.asAbsolutePath("dist/worker.cjs");
    const merger = new DiagnosticMerger();

    let client: WorkerClient | undefined;
    let connected = false;
    let generation = 0;

    const disposeClient = () => {
        connected = false;
        client?.[Symbol.dispose]();
        client = undefined;
        merger.clear();
    };

    context.subscriptions.push({ dispose: disposeClient });

    const log = (message: string, error?: unknown) => {
        if (error === undefined) output.info(message);
        else
            output.error(
                `${message}: ${error instanceof Error ? (error.stack ?? error.message) : String(error)}`,
            );
    };

    const connect = async (sdk: TypeScriptSDK, current: number) => {
        for (let attempt = 1; attempt <= CONNECT_ATTEMPTS; attempt++) {
            if (current !== generation) return;

            try {
                const pipe = await sdk.initializeAPIConnection();

                if (current !== generation || !client) return;

                await client.request("connect", { pipe });
                await client.request("configure", { settings: readSettings(ruleIds) });

                connected = true;
                log(`Connected to TypeScript ${sdk.version}.`);

                return;
            } catch (error) {
                log(`API connection attempt ${attempt} failed`, error);
            }
        }
    };

    /**
     * Asks the worker, or resolves to `fallback` when it is not connected, fails or times out.
     */
    const ask = <M extends WorkerMethod>(
        method: M,
        params: WorkerMethods[M]["params"],
        fallback: WorkerMethods[M]["result"],
    ): Promise<WorkerMethods[M]["result"]> => {
        const active = client;

        if (!connected || !active) return Promise.resolve(fallback);

        return withTimeout(
            active.request(method, params).catch((error: unknown) => {
                log(`${method} failed`, error);

                return fallback;
            }),
            fallback,
        );
    };

    const at = (params: {
        readonly textDocument: { readonly uri: string };
        readonly position: Position;
    }) => ({
        uri: params.textDocument.uri,
        position: { line: params.position.line, character: params.position.character },
    });

    context.subscriptions.push(
        found.api.onLanguageServerInitialized((sdk) => {
            const current = ++generation;

            disposeClient();

            if (!isSupportedVersion(sdk.version)) {
                output.warn(
                    `${found.id} runs TypeScript ${sdk.version}; lit diagnostics need 7.1 or later.`,
                );

                return;
            }

            client = new WorkerClient(workerPath, (error) => log("Analyzer worker failed", error));
            void connect(sdk, current);
        }),

        vscode.workspace.onDidChangeConfiguration((event) => {
            if (!event.affectsConfiguration(CONFIGURATION_SECTION) || !client) return;

            client
                .request("configure", { settings: readSettings(ruleIds) })
                .catch((error: unknown) => log("Failed to apply settings", error));
        }),

        vscode.workspace.onDidCloseTextDocument((document) => {
            merger.forget(document.uri.toString());
        }),

        found.api.registerLspMiddleware("textDocument/diagnostic", (report, { params }) => {
            const active = client;

            if (!connected || !active) return report;

            const { uri } = params.textDocument;

            return merger.merge(uri, report, () =>
                withTimeout(
                    active.request("diagnostics", { uri }).catch((error: unknown) => {
                        log(`Diagnostics failed for ${uri}`, error);

                        return [];
                    }),
                    [],
                ),
            );
        }),

        found.api.registerLspMiddleware("textDocument/codeAction", async (result, { params }) => {
            const active = client;

            if (!connected || !active) return result;

            const only = params.context.only;

            if (only && !only.some((kind) => kind === "quickfix" || "quickfix".startsWith(kind))) {
                return result;
            }

            const wantsLit = params.context.diagnostics.some(
                (diagnostic) => diagnostic.source === DIAGNOSTIC_SOURCE,
            );

            if (!wantsLit) return result;

            const actions = await withTimeout(
                active
                    .request("codeActions", {
                        uri: params.textDocument.uri,
                        range: { start: { ...params.range.start }, end: { ...params.range.end } },
                    })
                    .catch((error: unknown) => {
                        log(`Code actions failed for ${params.textDocument.uri}`, error);

                        return [];
                    }),
                [],
            );

            return actions.length === 0 ? result : [...(result ?? []), ...actions];
        }),

        // Inside a template TypeScript only offers globals that do not apply, so lit items replace its list.
        found.api.registerLspMiddleware("textDocument/completion", async (result, { params }) => {
            const items = await ask("completions", at(params), null);

            return items ? { isIncomplete: false, items } : result;
        }),

        found.api.registerLspMiddleware("textDocument/hover", async (result, { params }) => {
            return (await ask("hover", at(params), null)) ?? result;
        }),

        found.api.registerLspMiddleware("textDocument/definition", async (result, { params }) => {
            return (await ask("definition", at(params), null)) ?? result;
        }),

        // TypeScript's server rejects prepareRename inside templates before middleware runs,
        // so tag renames use a provider; VS Code moves on to TypeScript when this one rejects.
        vscode.languages.registerRenameProvider(RENAME_SELECTOR, {
            async prepareRename(document, position) {
                const result = await ask(
                    "prepareRename",
                    { uri: document.uri.toString(), position: toLspPosition(position) },
                    null,
                );

                if (!result) throw new Error("Not a custom element tag name.");

                return { range: toVscodeRange(result.range), placeholder: result.placeholder };
            },
            async provideRenameEdits(document, position, newName) {
                const edit = await ask(
                    "rename",
                    { uri: document.uri.toString(), position: toLspPosition(position), newName },
                    null,
                );

                if (!edit) return undefined;

                const workspaceEdit = new vscode.WorkspaceEdit();

                for (const [uri, edits] of Object.entries(edit.changes ?? {})) {
                    for (const { range, newText } of edits) {
                        workspaceEdit.replace(vscode.Uri.parse(uri), toVscodeRange(range), newText);
                    }
                }

                return workspaceEdit;
            },
        }),

        found.api.registerLspMiddleware("textDocument/foldingRange", async (result, { params }) => {
            const ranges = await ask("foldingRanges", { uri: params.textDocument.uri }, []);

            return ranges.length === 0 ? result : [...(result ?? []), ...ranges];
        }),
    );
}

const RENAME_SELECTOR: vscode.DocumentSelector = [
    "typescript",
    "typescriptreact",
    "javascript",
    "javascriptreact",
].map((language) => ({ language, scheme: "file" }));

function toLspPosition(position: vscode.Position): Position {
    return { line: position.line, character: position.character };
}

function toVscodeRange(range: { start: Position; end: Position }): vscode.Range {
    return new vscode.Range(
        range.start.line,
        range.start.character,
        range.end.line,
        range.end.character,
    );
}

export function deactivate(): void {}
