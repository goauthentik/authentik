/**
 * @file Worker request handlers, independent of the thread they run on.
 */

import { LitLanguageService } from "#core/service";
import type { LitPluginSettings } from "#core/settings";
import type { WorkerHandlers } from "#protocol";
import { snapshotResponseChanged } from "#snapshot-changes";
import { PipeTransport } from "#transport/pipe-transport";

import { API } from "typescript/sync";

/**
 * Owns the language server API connection and the service built on it.
 */
export class WorkerState implements Disposable {
    protected readonly pipeWorkerScript: string | URL;

    #api: API<true> | undefined;
    #service: LitLanguageService | undefined;
    #settings: LitPluginSettings = {};

    public readonly handlers: WorkerHandlers = {
        connect: ({ pipe }) => this.connect(pipe),
        configure: ({ settings }) => {
            this.#settings = settings;
            this.#service?.configure(settings);
        },
        diagnostics: ({ uri }) => this.#service?.getDiagnostics(uri) ?? [],
        codeActions: ({ uri, range }) => this.#service?.getCodeActions(uri, range) ?? [],
        completions: ({ uri, position }) => this.#service?.getCompletions(uri, position) ?? null,
        hover: ({ uri, position }) => this.#service?.getHover(uri, position) ?? null,
        definition: ({ uri, position }) => this.#service?.getDefinition(uri, position) ?? null,
        prepareRename: ({ uri, position }) => this.#service?.prepareRename(uri, position) ?? null,
        rename: ({ uri, position, newName }) =>
            this.#service?.rename(uri, position, newName) ?? null,
        foldingRanges: ({ uri }) => this.#service?.getFoldingRanges(uri) ?? [],
    };

    /**
     * @param pipeWorkerScript The built `pipe-worker` script.
     */
    public constructor(pipeWorkerScript: string | URL) {
        this.pipeWorkerScript = pipeWorkerScript;
    }

    public connect(pipe: string): void {
        this[Symbol.dispose]();

        let lastSnapshotResponse: string | undefined;

        // The sync client cannot open the pipe itself; API.fromLSPConnection throws.
        const transport = new PipeTransport({
            pipe,
            workerScript: this.pipeWorkerScript,
            onResponse: (method, value) => {
                if (method === "getCurrentLanguageServerSnapshot") lastSnapshotResponse = value;
            },
        });
        const api = new API({ transport }) as unknown as API<true>;

        this.#api = api;
        this.#service = new LitLanguageService((base) => {
            lastSnapshotResponse = undefined;

            const snapshot = api.getCurrentLanguageServerSnapshot(undefined, base);

            return { snapshot, changed: !base || snapshotResponseChanged(lastSnapshotResponse) };
        }, this.#settings);
    }

    public [Symbol.dispose](): void {
        try {
            this.#service?.[Symbol.dispose]();
            this.#api?.close();
        } catch {
            // The server may already be gone after a restart.
        }

        this.#service = undefined;
        this.#api = undefined;
    }
}
