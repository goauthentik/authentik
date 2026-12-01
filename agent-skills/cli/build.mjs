// Bundles the CLI into a single dependency-free ESM file so it can ship inside
// the skills directory and run anywhere Node 24+ is available.
import { build } from "esbuild";

await build({
    entryPoints: ["src/main.ts"],
    outfile: "dist/ak-agent.mjs",
    bundle: true,
    platform: "node",
    format: "esm",
    target: "node24",
    banner: {
        // Some dependencies are CommonJS and call require() for Node built-ins.
        js: '#!/usr/bin/env node\nimport { createRequire as __akCreateRequire } from "node:module";\nconst require = __akCreateRequire(import.meta.url);',
    },
    legalComments: "none",
    logLevel: "info",
});
