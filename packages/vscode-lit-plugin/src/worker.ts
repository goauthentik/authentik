/**
 * @file Worker thread entry: runs the synchronous analyzer off the extension host thread.
 */

import { parentPort } from "node:worker_threads";

import { WorkerState } from "#handlers";
import type { WorkerMethod, WorkerRequest, WorkerResponse } from "#protocol";

if (!parentPort) throw new Error("worker.ts must run in a worker thread");

const port = parentPort;
const state = new WorkerState(new URL("./pipe-worker.cjs", import.meta.url));

port.on("message", (request: WorkerRequest) => {
    let response: WorkerResponse;

    try {
        const handler = state.handlers[request.method] as (
            params: WorkerRequest<WorkerMethod>["params"],
        ) => unknown;

        response = { id: request.id, result: handler(request.params) };
    } catch (error) {
        response = {
            id: request.id,
            error:
                error instanceof Error
                    ? { message: error.message, stack: error.stack }
                    : { message: String(error) },
        };
    }

    port.postMessage(response);
});
