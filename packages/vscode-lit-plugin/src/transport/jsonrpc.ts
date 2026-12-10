/**
 * @file Minimal JSON-RPC client over a `Content-Length` framed stream.
 */

import type { Duplex } from "node:stream";

interface Pending {
    resolve: (value: unknown) => void;
    reject: (reason: Error) => void;
}

interface Message {
    id?: number | string | null;
    method?: string;
    result?: unknown;
    error?: { code: number; message: string };
}

const HEADER_END = "\r\n\r\n";
const METHOD_NOT_FOUND = -32601;

/**
 * Sends requests and resolves their responses. Requests from the other side
 * are answered with "method not found".
 */
export class JsonRpcConnection {
    protected readonly stream: Duplex;

    #buffer: Buffer = Buffer.alloc(0);
    #nextId = 0;
    #pending = new Map<number, Pending>();

    public constructor(stream: Duplex) {
        this.stream = stream;
        stream.on("data", (chunk: Buffer) => this.#receive(chunk));
        stream.on("close", () => this.#rejectAll(new Error("Connection closed")));
        stream.on("error", (error) => this.#rejectAll(error));
    }

    public sendRequest(method: string, params: unknown): Promise<unknown> {
        const id = this.#nextId++;

        return new Promise((resolve, reject) => {
            this.#pending.set(id, { resolve, reject });
            this.#write({
                jsonrpc: "2.0",
                id,
                method,
                ...(params !== undefined && { params }),
            });
        });
    }

    #write(message: object): void {
        const body = Buffer.from(JSON.stringify(message), "utf8");

        this.stream.write(`Content-Length: ${body.byteLength}${HEADER_END}`);
        this.stream.write(body);
    }

    #receive(chunk: Buffer): void {
        this.#buffer = this.#buffer.length === 0 ? chunk : Buffer.concat([this.#buffer, chunk]);

        for (;;) {
            const headerEnd = this.#buffer.indexOf(HEADER_END);

            if (headerEnd === -1) return;

            const headers = this.#buffer.subarray(0, headerEnd).toString("ascii");
            const length = Number(/Content-Length:\s*(\d+)/i.exec(headers)?.[1]);

            if (!Number.isFinite(length)) {
                this.stream.destroy(new Error(`Invalid JSON-RPC header: ${headers}`));

                return;
            }

            const bodyStart = headerEnd + HEADER_END.length;

            if (this.#buffer.length < bodyStart + length) return;

            const body = this.#buffer.subarray(bodyStart, bodyStart + length).toString("utf8");

            this.#buffer = this.#buffer.subarray(bodyStart + length);
            this.#dispatch(JSON.parse(body) as Message);
        }
    }

    #dispatch(message: Message): void {
        if (message.method !== undefined) {
            if (message.id !== undefined && message.id !== null) {
                this.#write({
                    jsonrpc: "2.0",
                    id: message.id,
                    error: {
                        code: METHOD_NOT_FOUND,
                        message: `Unhandled method ${message.method}`,
                    },
                });
            }

            return;
        }

        const pending = typeof message.id === "number" ? this.#pending.get(message.id) : undefined;

        if (!pending) return;

        this.#pending.delete(message.id as number);

        if (message.error) pending.reject(new Error(message.error.message));
        else pending.resolve(message.result);
    }

    #rejectAll(error: Error): void {
        for (const pending of this.#pending.values()) pending.reject(error);

        this.#pending.clear();
    }

    public dispose(): void {
        this.#rejectAll(new Error("Connection disposed"));
        this.stream.destroy();
    }
}
