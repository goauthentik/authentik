/**
 * @file I/O thread for the synchronous pipe transport: owns the socket and answers one request at a
 *   time.
 */

import { createConnection } from "node:net";
import type { MessagePort } from "node:worker_threads";
import { workerData } from "node:worker_threads";

import {
    type BridgeRequest,
    type BridgeResponse,
    type BridgeWorkerData,
    SIGNAL_INDEX,
} from "#transport/bridge";
import { JsonRpcConnection } from "#transport/jsonrpc";

const { pipe, signal, port } = workerData as Omit<BridgeWorkerData, "port"> & {
    port: MessagePort;
};
const flag = new Int32Array(signal);

function reply(response: BridgeResponse): void {
    port.postMessage(response);
    Atomics.store(flag, SIGNAL_INDEX, 1);
    Atomics.notify(flag, SIGNAL_INDEX);
}

function errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
}

const decoder = new TextDecoder();

async function handle(
    connection: JsonRpcConnection,
    request: BridgeRequest,
): Promise<BridgeResponse> {
    const text =
        typeof request.payload === "string" ? request.payload : decoder.decode(request.payload);
    const params: unknown = text.length === 0 ? undefined : JSON.parse(text);
    const result = await connection.sendRequest(request.method, params);

    if (!request.binary) {
        return { ok: true, value: result === undefined ? "" : JSON.stringify(result) };
    }

    const data = (result as { data?: string } | null | undefined)?.data;

    return {
        ok: true,
        value: data ? new Uint8Array(Buffer.from(data, "base64")) : new Uint8Array(),
    };
}

const socket = createConnection(pipe);

socket.once("error", (error) => reply({ ok: false, message: `Socket error: ${error.message}` }));

socket.once("connect", () => {
    const connection = new JsonRpcConnection(socket);

    port.on("message", (request: BridgeRequest) => {
        handle(connection, request).then(reply, (error: unknown) =>
            reply({ ok: false, message: errorMessage(error) }),
        );
    });

    reply({ ok: true, value: "" });
});
