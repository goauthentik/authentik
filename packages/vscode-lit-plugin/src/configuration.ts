/**
 * @file Reads the `lit-plugin.*` VS Code settings.
 */

import type { LitPluginSettings } from "#core/settings";

import type { LitAnalyzerRuleId, LitAnalyzerRules } from "@goauthentik/lit-analyzer";

import * as vscode from "vscode";

export const CONFIGURATION_SECTION = "lit-plugin";

const OPTION_KEYS = [
    "disable",
    "strict",
    "maxProjectImportDepth",
    "maxNodeModuleImportDepth",
    "securitySystem",
    "htmlTemplateTags",
    "cssTemplateTags",
    "dontShowSuggestions",
    "globalTags",
    "globalAttributes",
    "globalEvents",
    "customHtmlData",
] as const satisfies readonly (keyof LitPluginSettings)[];

function explicitValue<T>(
    configuration: vscode.WorkspaceConfiguration,
    key: string,
): T | undefined {
    const inspected = configuration.inspect<T>(key);

    return inspected?.workspaceFolderValue ?? inspected?.workspaceValue ?? inspected?.globalValue;
}

const RULE_PREFIX = `${CONFIGURATION_SECTION}.rules.`;

/**
 * Rule ids declared in the extension manifest's configuration.
 */
export function manifestRuleIds(packageJSON: {
    contributes?: { configuration?: { properties?: Record<string, unknown> } };
}): LitAnalyzerRuleId[] {
    return Object.keys(packageJSON.contributes?.configuration?.properties ?? {})
        .filter((key) => key.startsWith(RULE_PREFIX))
        .map((key) => key.slice(RULE_PREFIX.length) as LitAnalyzerRuleId);
}

/**
 * Settings the user set explicitly; defaults are left to the analyzer and tsconfig.
 */
export function readSettings(ruleIds: readonly LitAnalyzerRuleId[]): LitPluginSettings {
    const configuration = vscode.workspace.getConfiguration(CONFIGURATION_SECTION);
    const settings: Record<string, unknown> = {};

    for (const key of OPTION_KEYS) {
        const value = explicitValue(configuration, key);

        if (value !== undefined) settings[key] = value;
    }

    const rules: LitAnalyzerRules = {};

    for (const ruleId of ruleIds) {
        const value = explicitValue<string>(configuration, `rules.${ruleId}`);

        if (value === "off" || value === "warning" || value === "error") rules[ruleId] = value;
    }

    if (Object.keys(rules).length > 0) settings.rules = rules;

    return settings as LitPluginSettings;
}
