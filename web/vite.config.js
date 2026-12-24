/// <reference types="vitest/config" />

import { join } from "node:path";

import { createBundleDefinitions, DedupedPackages } from "#bundler/utils/node";
import { inlineCSSPlugin } from "#bundler/vite-plugin-lit-css/node";

import { resolvePackage } from "@goauthentik/core/paths/node";

import { playwright } from "@vitest/browser-playwright";
import { defaultClientConditions, defineConfig, searchForWorkspaceRoot } from "vite";

const patternflyPath = resolvePackage("@patternfly/patternfly", import.meta);

// `@goauthentik/elements` is linked from outside web, so the dev server needs to know how to read
// it.
const elementsPath = join(import.meta.dirname, "..", "packages", "elements");

// `bundler` resolves workspace packages to their TypeScript sources; see `scripts/build-web.ts`.
const resolveConditions = ["bundler", ...defaultClientConditions];

export default defineConfig({
    define: createBundleDefinitions(),
    resolve: {
        alias: {
            "./assets/fonts": join(patternflyPath, "assets", "fonts"),
            "./assets/pficon": join(patternflyPath, "assets", "pficon"),
        },
        conditions: resolveConditions,
        dedupe: [...DedupedPackages],
    },
    optimizeDeps: {
        // Fixes dependency resolution issue associated with `npm link`ed packages.
        include: ["@goauthentik/api"],
    },
    plugins: [
        // ---
        inlineCSSPlugin(),
    ],

    test: {
        dir: "./test",
        exclude: [
            "**/node_modules/**",
            "**/dist/**",
            "**/out/**",
            "**/.{idea,git,cache,output,temp}/**",
            "**/{karma,rollup,webpack,vite,vitest,jest,ava,babel,nyc,cypress,tsup,build,eslint,prettier}.config.*",
        ],
        // Since Vitest 5, inline projects extend this config by default, which would
        // re-apply the root `test.dir` and plugins. Each project declares its own.
        projects: [
            {
                extends: false,
                // The root `tsconfig.json` excludes `src/**/*.test.ts`, so `vite:oxc`'s
                // per-file tsconfig discovery bails with `[TSCONFIG_ERROR] Tsconfig not
                // found` on co-located `src/**/*.unit.test.ts`. Disabling tsconfig
                // discovery for this Node project lets oxc transform those files while
                // leaving `build:types` (`tsc -p .`) and the root excludes untouched.
                // `tsconfig` is forwarded to oxc's transform at runtime but is omitted
                // from vite's `OxcOptions` type, so the assertion adds it back to keep
                // `tsc -p .` clean.
                oxc: /** @type {import("vite").OxcOptions & { tsconfig: false }} */ ({
                    tsconfig: false,
                    // Without tsconfig discovery, oxc no longer sees `experimentalDecorators`.
                    decorator: { legacy: true },
                }),
                test: {
                    include: ["./test/unit/**/*.{test,spec}.ts", "**/*.unit.{test,spec}.ts"],
                    name: "Unit Tests",
                    environment: "node",
                    setupFiles: ["./test/unit/setup.ts"],
                    typecheck: {
                        tsconfig: "./tsconfig.unit.json",
                    },
                },
            },
            {
                extends: false,
                // Projects do not inherit the root plugin list, and elements
                // import their stylesheets as text for `unsafeCSS`. Without
                // this the CSS resolves to a Vite style side-effect with no
                // default export, and importing any AKElement throws.
                plugins: [inlineCSSPlugin()],
                // Not inherited from the root either; see `DedupedPackages`.
                resolve: { conditions: resolveConditions, dedupe: [...DedupedPackages] },
                server: {
                    fs: { allow: [searchForWorkspaceRoot(import.meta.dirname), elementsPath] },
                },
                test: {
                    setupFiles: ["./test/lit/setup.js"],

                    include: ["./browser/**/*.{test,spec}.ts", "**/*.browser.{test,spec}.ts"],
                    name: "Browser Tests",
                    browser: {
                        enabled: true,
                        headless: true,
                        provider: playwright(),

                        instances: [
                            {
                                browser: "chromium",
                            },
                        ],
                    },
                },
            },
        ],
    },
});
