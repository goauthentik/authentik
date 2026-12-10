/**
 * @file A minimal LSP client for a real TypeScript 7 language server.
 */

import { type ChildProcess, spawn } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

interface Message {
    id?: number;
    method?: string;
    params?: { items?: unknown[] };
    result?: unknown;
    error?: { message: string };
}

async function tscPath(): Promise<string> {
    const packageJson = createRequire(import.meta.url).resolve("typescript/package.json");
    const module = (await import(
        pathToFileURL(join(dirname(packageJson), "lib/getExePath.js")).href
    )) as {
        default: (modules: object) => string;
    };

    return module.default({
        fs: await import("node:fs"),
        module: await import("node:module"),
        path: await import("node:path"),
        url: await import("node:url"),
    });
}

/**
 * Runs `tsc --lsp --stdio` rooted at a directory.
 */
export class LanguageServer implements AsyncDisposable {
    protected readonly process: ChildProcess;

    #buffer: Buffer = Buffer.alloc(0);
    #nextId = 0;
    #pending = new Map<number, (message: Message) => void>();

    protected constructor(process: ChildProcess) {
        this.process = process;
        process.stdout!.on("data", (chunk: Buffer) => this.#receive(chunk));
    }

    public static async start(root: string): Promise<LanguageServer> {
        const server = new LanguageServer(
            spawn(await tscPath(), ["--lsp", "--stdio"], { stdio: ["pipe", "pipe", "ignore"] }),
        );
        const rootUri = pathToFileURL(root).href;

        await server.request("initialize", {
            processId: process.pid,
            rootUri,
            capabilities: {},
            workspaceFolders: [{ uri: rootUri, name: "test" }],
        });
        server.notify("initialized", {});

        return server;
    }

    #write(message: object): void {
        const body = Buffer.from(JSON.stringify({ jsonrpc: "2.0", ...message }));

        this.process.stdin!.write(`Content-Length: ${body.length}\r\n\r\n`);
        this.process.stdin!.write(body);
    }

    #receive(chunk: Buffer): void {
        this.#buffer = Buffer.concat([this.#buffer, chunk]);

        for (;;) {
            const end = this.#buffer.indexOf("\r\n\r\n");

            if (end === -1) return;

            const length = Number(
                /Content-Length: (\d+)/.exec(this.#buffer.subarray(0, end).toString())?.[1],
            );

            if (this.#buffer.length < end + 4 + length) return;

            const message = JSON.parse(
                this.#buffer.subarray(end + 4, end + 4 + length).toString(),
            ) as Message;

            this.#buffer = this.#buffer.subarray(end + 4 + length);

            if (message.method !== undefined && message.id !== undefined) {
                const result =
                    message.method === "workspace/configuration"
                        ? (message.params?.items ?? []).map(() => null)
                        : null;

                this.#write({ id: message.id, result });
            } else if (message.method === undefined && message.id !== undefined) {
                this.#pending.get(message.id)?.(message);
                this.#pending.delete(message.id);
            }
        }
    }

    public request<T>(method: string, params: unknown): Promise<T> {
        const id = this.#nextId++;

        return new Promise((resolve, reject) => {
            this.#pending.set(id, (message) =>
                message.error
                    ? reject(new Error(message.error.message))
                    : resolve(message.result as T),
            );
            this.#write({ id, method, params });
        });
    }

    public notify(method: string, params: unknown): void {
        this.#write({ method, params });
    }

    public async [Symbol.asyncDispose](): Promise<void> {
        this.process.kill();
    }
}
