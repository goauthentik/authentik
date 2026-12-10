/**
 * @file The synchronous pipe transport against a JSON-RPC server on another thread.
 */

import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Worker } from "node:worker_threads";

import { snapshotResponseChanged } from "#snapshot-changes";
import { PipeTransport } from "#transport/pipe-transport";

import { describe, expect, it, onTestFinished } from "vitest";

const SERVER = `
const { createServer } = require("node:net");
const { workerData, parentPort } = require("node:worker_threads");
const server = createServer((socket) => {
    let buffer = Buffer.alloc(0);
    const write = (message) => {
        const body = Buffer.from(JSON.stringify({ jsonrpc: "2.0", ...message }));
        socket.write("Content-Length: " + body.length + "\\r\\n\\r\\n");
        socket.write(body);
    };
    socket.on("data", (chunk) => {
        buffer = Buffer.concat([buffer, chunk]);
        for (;;) {
            const end = buffer.indexOf("\\r\\n\\r\\n");
            if (end === -1) return;
            const length = Number(/Content-Length: (\\d+)/.exec(buffer.subarray(0, end).toString())[1]);
            if (buffer.length < end + 4 + length) return;
            const message = JSON.parse(buffer.subarray(end + 4, end + 4 + length).toString());
            buffer = buffer.subarray(end + 4 + length);
            if (message.method === "fail") write({ id: message.id, error: { code: 1, message: "nope" } });
            else if (message.method === "binary") write({ id: message.id, result: { data: Buffer.from("bytés").toString("base64") } });
            else write({ id: message.id, result: { method: message.method, params: message.params } });
        }
    });
});
server.listen(workerData.pipe, () => parentPort.postMessage("listening"));
`;

async function startServer(): Promise<string> {
    const pipe = join(mkdtempSync(join(tmpdir(), "lit-pipe-")), "socket");
    const worker = new Worker(SERVER, {
        eval: true,
        workerData: { pipe },
    });

    onTestFinished(async () => {
        await worker.terminate();
    });

    await new Promise((resolve) => worker.once("message", resolve));

    return pipe;
}

const workerScript = new URL("../src/transport/pipe-worker.ts", import.meta.url);

describe("PipeTransport", () => {
    it("performs text and binary requests synchronously", async () => {
        const pipe = await startServer();
        const responses: string[] = [];
        const transport = new PipeTransport({
            pipe,
            workerScript,
            onResponse: (method) => responses.push(method),
        });

        onTestFinished(() => transport.close());

        expect(JSON.parse(transport.requestSync("echo", JSON.stringify({ a: "ü" })))).toEqual({
            method: "echo",
            params: { a: "ü" },
        });
        expect(JSON.parse(transport.requestSync("initialize", "null"))).toEqual({
            method: "initialize",
            params: null,
        });
        expect(
            new TextDecoder().decode(
                transport.requestBinarySync("binary", new TextEncoder().encode("{}")),
            ),
        ).toBe("bytés");
        expect(() => transport.requestSync("fail", "{}")).toThrow("nope");
        expect(responses).toEqual(["echo", "initialize"]);
    });

    it("fails to connect to a missing pipe", () => {
        expect(
            () =>
                new PipeTransport({
                    pipe: join(tmpdir(), "lit-missing-pipe"),
                    workerScript,
                    timeoutMs: 5_000,
                }),
        ).toThrow(/Socket error/);
    });
});

describe("snapshotResponseChanged", () => {
    it("detects project changes relative to the base", () => {
        expect(snapshotResponseChanged(JSON.stringify({ snapshot: 2, projects: [] }))).toBe(false);
        expect(
            snapshotResponseChanged(
                JSON.stringify({ snapshot: 2, projects: [], changes: { changedProjects: {} } }),
            ),
        ).toBe(false);
        expect(
            snapshotResponseChanged(
                JSON.stringify({ projects: [], changes: { changedProjects: { a: null } } }),
            ),
        ).toBe(true);
        expect(snapshotResponseChanged(JSON.stringify({ projects: [{}] }))).toBe(true);
        expect(snapshotResponseChanged(undefined)).toBe(true);
    });
});
