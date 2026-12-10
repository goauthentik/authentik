/**
 * @file A synchronous TypeScript API transport over the language server's API pipe.
 */

import { MessageChannel, receiveMessageOnPort, Worker } from "node:worker_threads";

import {
    type BridgeRequest,
    type BridgeResponse,
    type BridgeWorkerData,
    SIGNAL_INDEX,
} from "#transport/bridge";

import type { SyncTransport } from "typescript/sync/transport";

const DEFAULT_TIMEOUT_MS = 120_000;

export interface PipeTransportOptions {
    pipe: string;
    /**
     * Path or URL of the built `pipe-worker` script.
     */
    workerScript: string | URL;
    timeoutMs?: number;
    /**
     * Observes each successful text response.
     */
    onResponse?: (method: string, value: string) => void;
}

/**
 * Blocks the calling thread while an I/O worker performs each request on the
 * socket. The sync client cannot connect to a pipe itself.
 */
export class PipeTransport implements SyncTransport {
    public lastBytesSent = 0;
    public lastBytesReceived = 0;

    protected readonly worker: Worker;
    protected readonly port: MessageChannel["port1"];
    protected readonly flag: Int32Array;
    protected readonly timeoutMs: number;
    protected readonly onResponse: PipeTransportOptions["onResponse"];

    #closed = false;

    public constructor({
        pipe,
        workerScript,
        timeoutMs = DEFAULT_TIMEOUT_MS,
        onResponse,
    }: PipeTransportOptions) {
        const signal = new SharedArrayBuffer(4);
        const { port1, port2 } = new MessageChannel();

        this.flag = new Int32Array(signal);
        this.port = port1;
        this.timeoutMs = timeoutMs;
        this.onResponse = onResponse;
        this.worker = new Worker(workerScript, {
            workerData: { pipe, signal, port: port2 } satisfies Omit<BridgeWorkerData, "port"> & {
                port: typeof port2;
            },
            transferList: [port2],
        });
        this.worker.unref();

        try {
            this.#await();
        } catch (error) {
            this.close();
            throw error;
        }
    }

    #await(): string | Uint8Array {
        const deadline = Date.now() + this.timeoutMs;

        for (;;) {
            const received = receiveMessageOnPort(this.port);

            if (received) {
                Atomics.store(this.flag, SIGNAL_INDEX, 0);

                const response = received.message as BridgeResponse;

                if (!response.ok) throw new Error(response.message);

                return response.value;
            }

            const remaining = deadline - Date.now();

            if (remaining <= 0) throw new Error("TypeScript API request timed out");

            Atomics.wait(this.flag, SIGNAL_INDEX, 0, remaining);
        }
    }

    #request(request: BridgeRequest): string | Uint8Array {
        if (this.#closed) throw new Error("Transport is closed");

        Atomics.store(this.flag, SIGNAL_INDEX, 0);
        this.port.postMessage(request);

        const value = this.#await();

        this.lastBytesSent =
            typeof request.payload === "string"
                ? request.payload.length
                : request.payload.byteLength;
        this.lastBytesReceived = typeof value === "string" ? value.length : value.byteLength;

        return value;
    }

    public requestSync(method: string, payload: string): string {
        const value = this.#request({ method, payload, binary: false }) as string;

        this.onResponse?.(method, value);

        return value;
    }

    public requestBinarySync(method: string, payload: Uint8Array): Uint8Array {
        return this.#request({ method, payload, binary: true }) as Uint8Array;
    }

    public close(): void {
        if (this.#closed) return;

        this.#closed = true;
        this.port.close();
        void this.worker.terminate();
    }
}
