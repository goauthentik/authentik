/**
 * @file Extension host side of the analyzer worker.
 */

import { Worker } from "node:worker_threads";

import type { WorkerMethod, WorkerMethods, WorkerRequest, WorkerResponse } from "#protocol";

interface Pending {
    resolve: (value: unknown) => void;
    reject: (reason: Error) => void;
}

/**
 * Sends requests to the worker and resolves them in reply order.
 */
export class WorkerClient implements Disposable {
    protected readonly worker: Worker;

    #nextId = 0;
    #pending = new Map<number, Pending>();

    public constructor(scriptPath: string, onError: (error: Error) => void) {
        this.worker = new Worker(scriptPath);
        this.worker.on("message", (response: WorkerResponse) => this.#settle(response));
        this.worker.on("error", (cause: unknown) => {
            const error = cause instanceof Error ? cause : new Error(String(cause));

            onError(error);
            this.#rejectAll(error);
        });
        this.worker.on("exit", (code) => {
            this.#rejectAll(new Error(`Lit analyzer worker exited with code ${code}`));
        });
    }

    public request<M extends WorkerMethod>(
        method: M,
        params: WorkerMethods[M]["params"],
    ): Promise<WorkerMethods[M]["result"]> {
        const id = this.#nextId++;
        const message: WorkerRequest<M> = { id, method, params };

        return new Promise((resolve, reject) => {
            this.#pending.set(id, { resolve: resolve as (value: unknown) => void, reject });
            this.worker.postMessage(message);
        });
    }

    #settle(response: WorkerResponse): void {
        const pending = this.#pending.get(response.id);

        if (!pending) return;

        this.#pending.delete(response.id);

        if ("error" in response) {
            const error = new Error(response.error.message);

            error.stack = response.error.stack;
            pending.reject(error);
        } else {
            pending.resolve(response.result);
        }
    }

    #rejectAll(error: Error): void {
        for (const pending of this.#pending.values()) pending.reject(error);

        this.#pending.clear();
    }

    public [Symbol.dispose](): void {
        this.#rejectAll(new Error("Lit analyzer worker disposed"));
        void this.worker.terminate();
    }
}
