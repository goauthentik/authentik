/**
 * @file The worker handlers against a real TypeScript 7 language server.
 */

import { mkdtempSync, realpathSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { WorkerState } from "#handlers";
import { LanguageServer } from "#test/language-server";

import { expect, it } from "vitest";

const SOURCE = `const html = (strings: TemplateStringsArray, ...values: unknown[]) => ({ strings, values });
const flag: boolean = Math.random() > 0.5;
export const template = html\`<input maxlength="\${flag}" /><unknown-thing></unknown-thing>\`;
`;

it("analyzes the language server's snapshot with tsconfig plugin options", async () => {
    const root = realpathSync(mkdtempSync(join(tmpdir(), "lit-lsp-")));

    writeFileSync(
        join(root, "tsconfig.json"),
        JSON.stringify({
            compilerOptions: {
                target: "es2022",
                module: "preserve",
                strict: true,
                skipLibCheck: true,
                plugins: [{ name: "ts-lit-plugin", rules: { "no-unknown-tag-name": "error" } }],
            },
            include: ["*.ts"],
        }),
    );
    writeFileSync(join(root, "element.ts"), SOURCE);

    await using server = await LanguageServer.start(root);
    using state = new WorkerState(new URL("../src/transport/pipe-worker.ts", import.meta.url));

    const uri = pathToFileURL(join(root, "element.ts")).href;

    server.notify("textDocument/didOpen", {
        textDocument: { uri, languageId: "typescript", version: 1, text: SOURCE },
    });
    await server.request("textDocument/diagnostic", { textDocument: { uri } });

    const { pipe } = await server.request<{ pipe: string }>("custom/initializeAPISession", {});

    state.handlers.connect({ pipe });

    const diagnostics = state.handlers.diagnostics({ uri });
    const line = SOURCE.split("\n")[2]!;

    expect(diagnostics.map(({ code, range }) => [code, range.start])).toEqual([
        ["no-boolean-in-attribute-binding", { line: 2, character: line.indexOf("maxlength") }],
        ["no-unknown-tag-name", { line: 2, character: line.indexOf("unknown-thing") }],
    ]);

    const completions = state.handlers.completions({
        uri,
        position: { line: 2, character: line.indexOf("maxlength") + 3 },
    });

    expect(completions?.find(({ label }) => label === "maxlength")).toMatchObject({
        textEdit: {
            range: {
                start: { line: 2, character: line.indexOf("maxlength") },
                end: { line: 2, character: line.indexOf("maxlength") + "maxlength".length },
            },
            newText: "maxlength",
        },
    });

    const hover = state.handlers.hover({
        uri,
        position: { line: 2, character: line.indexOf("<input") + 2 },
    });

    expect(hover?.contents).toMatchObject({ value: expect.stringContaining("<input>") });
    expect(state.handlers.hover({ uri, position: { line: 1, character: 7 } })).toBeNull();

    const actions = state.handlers.codeActions({ uri, range: diagnostics[0]!.range });

    expect(actions.map((action) => action.edit?.changes?.[uri])).toEqual([
        [{ range: diagnostics[0]!.range, newText: "?maxlength" }],
    ]);

    const edited = SOURCE.replace("<unknown-thing></unknown-thing>", "");

    server.notify("textDocument/didChange", {
        textDocument: { uri, version: 2 },
        contentChanges: [{ text: edited }],
    });
    await server.request("textDocument/diagnostic", { textDocument: { uri } });

    expect(state.handlers.diagnostics({ uri }).map(({ code }) => code)).toEqual([
        "no-boolean-in-attribute-binding",
    ]);
}, 60_000);
