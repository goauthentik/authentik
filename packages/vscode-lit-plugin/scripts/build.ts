/**
 * @file Bundles the extension host entry and the analyzer worker.
 */

import { readFile, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { build, type BuildOptions, type Plugin } from "esbuild";

const root = fileURLToPath(new URL("..", import.meta.url));

const common = {
    absWorkingDir: root,
    bundle: true,
    format: "cjs",
    platform: "node",
    target: "node22",
    sourcemap: true,
    logLevel: "info",
    // The TypeScript API reads import.meta.url; give CJS output a value for it.
    define: { "import.meta.url": "__importMetaUrl" },
    banner: { js: 'const __importMetaUrl = require("node:url").pathToFileURL(__filename).href;' },
} satisfies BuildOptions;

/**
 * Turns `createRequire(import.meta.url)("x")` into `require("x")` so esbuild bundles the module.
 */
const inlineCreateRequire: Plugin = {
    name: "inline-create-require",
    setup(context) {
        context.onLoad({ filter: /lit-analyzer[\\/]src[\\/].*\.ts$/ }, async ({ path }) => {
            const source = await readFile(path, "utf8");

            if (!source.includes("createRequire(import.meta.url)")) return undefined;

            return {
                contents: source.replaceAll("createRequire(import.meta.url)(", "require("),
                loader: "ts",
            };
        });
    },
};

await rm(new URL("../dist", import.meta.url), { recursive: true, force: true });

await Promise.all([
    build({
        ...common,
        entryPoints: { extension: "src/extension.ts" },
        outExtension: { ".js": ".cjs" },
        outdir: "dist",
        external: ["vscode"],
    }),
    build({
        ...common,
        entryPoints: { "worker": "src/worker.ts", "pipe-worker": "src/transport/pipe-worker.ts" },
        plugins: [inlineCreateRequire],
        // The vscode-*-languageservice UMD entries use requires esbuild cannot follow.
        mainFields: ["module", "main"],
        outExtension: { ".js": ".cjs" },
        outdir: "dist",
    }),
]);
