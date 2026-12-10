/**
 * @file Oxlint configuration
 */

import type { OxlintConfig } from "@goauthentik/oxlint-config";

const { default: createOxlintConfig } = await import("@goauthentik/oxlint-config-dev").catch(() => {
    console.debug("Fallback to published @goauthentik/oxlint-config");

    return import("@goauthentik/oxlint-config");
});

const config: OxlintConfig = createOxlintConfig({ lit: true, react: true, padding: true });

export default config;
