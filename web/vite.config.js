/// <reference types="vitest/config" />

import { join } from "node:path";

import { createBundleDefinitions } from "#bundler/utils/node";
import { inlineCSSPlugin } from "#bundler/vite-plugin-lit-css/node";

import { resolvePackage } from "@goauthentik/core/paths/node";

import { playwright } from "@vitest/browser-playwright";
import { defineConfig } from "vite";

const patternflyPath = resolvePackage("@patternfly/patternfly", import.meta);

export default defineConfig({
    define: createBundleDefinitions(),
    resolve: {
        alias: {
            "./assets/fonts": join(patternflyPath, "assets", "fonts"),
            "./assets/pficon": join(patternflyPath, "assets", "pficon"),
        },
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
                test: {
                    setupFiles: ["./test/lit/setup.js"],

                    // Co-located component tests only. `test/browser` holds the
                    // end-to-end suite, which `playwright.config.js` owns via its
                    // own `testDir`; listing it here would run those specs under
                    // Vitest's browser runner, where the `#e2e` fixtures don't exist.
                    include: ["**/*.browser.{test,spec}.ts"],
                    name: "Component Tests",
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
