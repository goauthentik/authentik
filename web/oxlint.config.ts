/**
 * @file Oxlint configuration
 */

import type { OxlintConfig } from "@goauthentik/oxlint-config";

const { default: createOxlintConfig } = await import("@goauthentik/oxlint-config-dev").catch(() => {
    console.debug("Fallback to published @goauthentik/oxlint-config");

    return import("@goauthentik/oxlint-config");
});

/**
 * Specifiers a `*.routes.ts` may import statically.
 *
 * Every interface's route table imports every route module at boot, so anything reachable from one
 * statically lands in that interface's entry bundle. Pages are named through `load()` instead.
 */
const RouteModuleImports = [
    "lit",
    "lit/*",
    "lit-html",
    "lit-html/*",
    "@lit/localize",
    "@goauthentik/api",
    "#elements/router/core/*",
    "#elements/types",
    "#common/ui/locale/*",
];

const config: OxlintConfig = createOxlintConfig({
    lit: true,
    react: true,
    padding: true,
    overrides: {
        overrides: [
            {
                files: ["**/*.routes.ts"],
                rules: {
                    "goauthentik/static-import-allowlist": [
                        "error",
                        {
                            allow: RouteModuleImports,
                            message:
                                "A route module stays cheap to import: name pages through a route's `load()`, and use `import type` for their types.",
                        },
                    ],
                },
            },
        ],
    },
});

export default config;
