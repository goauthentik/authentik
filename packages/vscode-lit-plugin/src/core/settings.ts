/**
 * @file Editor settings layered over the tsconfig plugin options.
 */

import type { LitAnalyzerUserConfig } from "@goauthentik/lit-analyzer";

/**
 * Analyzer options set in the editor. Only explicitly set values are present.
 */
export type LitPluginSettings = LitAnalyzerUserConfig;

/**
 * Merges editor settings over the tsconfig plugin options; rules merge per rule.
 */
export function mergeSettings(
    fromTsConfig: LitAnalyzerUserConfig | undefined,
    settings: LitPluginSettings,
    cwd: string,
): LitAnalyzerUserConfig {
    const base = fromTsConfig ?? {};

    return {
        cwd,
        ...base,
        ...settings,
        rules: { ...base.rules, ...settings.rules },
    };
}
