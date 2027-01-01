/**
 * @file Oxlint configuration
 */

import type { OxlintConfig } from "@goauthentik/oxlint-config";

const { default: createOxlintConfig } = await import("@goauthentik/oxlint-config-dev").catch(() => {
    console.debug("Fallback to published @goauthentik/oxlint-config");

    return import("@goauthentik/oxlint-config");
});

const config: OxlintConfig = createOxlintConfig({
    lit: true,
    react: true,
    padding: true,
    overrides: {
        overrides: [
            {
                // SFE targets legacy browsers and intentionally depends directly on lit-html@1.
                files: ["packages/sfe/**"],
                rules: {
                    "no-restricted-imports": "off",
                },
            },
        ],
    },
});

export default config;
