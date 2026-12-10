/**
 * @file Analyzer configuration: rule severities, template tags and global HTML additions.
 */

import type { HTMLDataV1 } from "vscode-html-languageservice";

export type LitAnalyzerRuleSeverity =
    | "on"
    | "off"
    | "warn"
    | "warning"
    | "error"
    | 0
    | 1
    | 2
    | true
    | false;

/**
 * Non-strict and strict default severity for each rule.
 */
const DEFAULT_RULES_SEVERITY = {
    "no-unknown-tag-name": ["off", "warn"],
    "no-missing-import": ["off", "warn"],
    "no-unclosed-tag": ["warn", "error"],
    "no-unknown-attribute": ["off", "warn"],
    "no-unknown-property": ["off", "warn"],
    "no-unknown-event": ["off", "off"],
    "no-unknown-slot": ["off", "warn"],
    "no-unintended-mixed-binding": ["warn", "warn"],
    "no-invalid-boolean-binding": ["error", "error"],
    "no-expressionless-property-binding": ["error", "error"],
    "no-noncallable-event-binding": ["error", "error"],
    "no-boolean-in-attribute-binding": ["error", "error"],
    "no-complex-attribute-binding": ["error", "error"],
    "no-nullable-attribute-binding": ["error", "error"],
    "no-incompatible-type-binding": ["error", "error"],
    "no-invalid-directive-binding": ["error", "error"],
    "no-incompatible-property-type": ["warn", "error"],
    "no-invalid-attribute-name": ["error", "error"],
    "no-invalid-tag-name": ["error", "error"],
    "no-invalid-css": ["warn", "error"],
    "no-property-visibility-mismatch": ["off", "warning"],
    "no-legacy-attribute": ["off", "off"],
    "no-missing-element-type-definition": ["off", "off"],
} as const satisfies Record<string, readonly [LitAnalyzerRuleSeverity, LitAnalyzerRuleSeverity]>;

export type LitAnalyzerRuleId = keyof typeof DEFAULT_RULES_SEVERITY;

export type LitAnalyzerRules = Partial<
    Record<LitAnalyzerRuleId, LitAnalyzerRuleSeverity | [LitAnalyzerRuleSeverity]>
>;

export const ALL_RULE_IDS = (Object.keys(DEFAULT_RULES_SEVERITY) as LitAnalyzerRuleId[]).sort();

/**
 * Codes follow alphabetical rule order from 2300; users should refer to rules by id.
 */
export const RULE_ID_CODE_MAP = Object.fromEntries(
    ALL_RULE_IDS.map((ruleId, index) => [ruleId, index + 2300]),
) as Record<LitAnalyzerRuleId, number>;

export function isRuleId(value: string): value is LitAnalyzerRuleId {
    return Object.hasOwn(DEFAULT_RULES_SEVERITY, value);
}

export function ruleIdCode(ruleId: LitAnalyzerRuleId): number {
    return RULE_ID_CODE_MAP[ruleId];
}

export type LitDiagnosticSeverity = "error" | "warning";

export type LitAnalyzerLogging = "off" | "error" | "warn" | "debug" | "verbose";

export type LitSecuritySystem = "off" | "ClosureSafeTypes";

export interface LitAnalyzerConfig {
    strict: boolean;
    rules: LitAnalyzerRules;
    securitySystem: LitSecuritySystem;

    disable: boolean;
    logging: LitAnalyzerLogging;
    cwd: string;
    format: { disable: boolean };
    dontShowSuggestions: boolean;
    dontSuggestConfigChanges: boolean;
    maxNodeModuleImportDepth: number;
    maxProjectImportDepth: number;

    htmlTemplateTags: string[];
    cssTemplateTags: string[];

    globalTags: string[];
    globalAttributes: string[];
    globalEvents: string[];
    customHtmlData: (string | HTMLDataV1)[] | string | HTMLDataV1;
}

export function ruleSeverity(
    rules: LitAnalyzerConfig | LitAnalyzerRules,
    ruleId: LitAnalyzerRuleId,
): LitAnalyzerRuleSeverity {
    const map = isConfig(rules) ? rules.rules : rules;
    const value = map[ruleId] ?? "off";

    return Array.isArray(value) ? value[0] : value;
}

function isConfig(value: LitAnalyzerConfig | LitAnalyzerRules): value is LitAnalyzerConfig {
    return typeof (value as LitAnalyzerConfig).rules === "object";
}

export function isRuleDisabled(config: LitAnalyzerConfig, ruleId: LitAnalyzerRuleId): boolean {
    const severity = ruleSeverity(config, ruleId);

    return severity === "off" || severity === 0 || severity === false;
}

export function isRuleEnabled(config: LitAnalyzerConfig, ruleId: LitAnalyzerRuleId): boolean {
    return !isRuleDisabled(config, ruleId);
}

export function litDiagnosticRuleSeverity(
    config: LitAnalyzerConfig,
    ruleId: LitAnalyzerRuleId,
): LitDiagnosticSeverity {
    const severity = ruleSeverity(config, ruleId);

    return severity === "error" || severity === 2 ? "error" : "warning";
}

type DeprecatedOptions = Partial<
    Record<
        | "skipSuggestions"
        | "externalHtmlTagNames"
        | "skipMissingImports"
        | "skipUnknownTags"
        | "skipUnknownAttributes"
        | "skipUnknownProperties"
        | "skipUnknownSlots"
        | "skipCssChecks"
        | "checkUnknownEvents"
        | "skipTypeChecking",
        unknown
    >
>;

export type LitAnalyzerUserConfig = Partial<LitAnalyzerConfig> & DeprecatedOptions;

/**
 * A negative depth means unlimited.
 */
function parseImportDepth(value: number | undefined, defaultValue: number): number {
    if (value === undefined || value === null) return defaultValue;

    return value < 0 ? Infinity : value;
}

/**
 * Fills a partial user configuration with defaults.
 */
export function makeConfig(userOptions: LitAnalyzerUserConfig = {}): LitAnalyzerConfig {
    const securitySystem =
        userOptions.securitySystem === "ClosureSafeTypes" ? "ClosureSafeTypes" : "off";

    return {
        strict: userOptions.strict ?? false,
        rules: makeRules(userOptions),
        securitySystem,

        disable: userOptions.disable ?? false,
        logging: userOptions.logging ?? "off",
        cwd: userOptions.cwd ?? process.cwd(),
        format: { disable: userOptions.format?.disable ?? false },
        dontSuggestConfigChanges: userOptions.dontSuggestConfigChanges ?? false,
        dontShowSuggestions:
            userOptions.dontShowSuggestions ?? userOptions.skipSuggestions === true,
        maxProjectImportDepth: parseImportDepth(userOptions.maxProjectImportDepth, Infinity),
        maxNodeModuleImportDepth: parseImportDepth(userOptions.maxNodeModuleImportDepth, 1),

        htmlTemplateTags: userOptions.htmlTemplateTags ?? ["html", "raw"],
        cssTemplateTags: userOptions.cssTemplateTags ?? ["css"],

        globalTags:
            userOptions.globalTags ??
            (Array.isArray(userOptions.externalHtmlTagNames)
                ? (userOptions.externalHtmlTagNames as string[])
                : []),
        globalAttributes: userOptions.globalAttributes ?? [],
        globalEvents: userOptions.globalEvents ?? [],
        customHtmlData: userOptions.customHtmlData ?? [],
    };
}

export function makeRules(userOptions: LitAnalyzerUserConfig): LitAnalyzerRules {
    const strict = userOptions.strict ?? false;
    const defaults = Object.fromEntries(
        ALL_RULE_IDS.map((ruleId) => [ruleId, DEFAULT_RULES_SEVERITY[ruleId][strict ? 1 : 0]]),
    ) as LitAnalyzerRules;

    return { ...defaults, ...deprecatedRules(userOptions), ...userOptions.rules };
}

function deprecatedRules(userOptions: LitAnalyzerUserConfig): LitAnalyzerRules {
    const rules: LitAnalyzerRules = {};

    if (userOptions.skipMissingImports === true) rules["no-missing-import"] = "off";
    if (userOptions.skipUnknownTags === true) rules["no-unknown-tag-name"] = "off";
    if (userOptions.skipUnknownAttributes === true) rules["no-unknown-attribute"] = "off";
    if (userOptions.skipUnknownProperties === true) rules["no-unknown-property"] = "off";
    if (userOptions.skipUnknownSlots === true) rules["no-unknown-slot"] = "off";
    if (userOptions.skipCssChecks === true) rules["no-invalid-css"] = "off";
    if (userOptions.checkUnknownEvents === true) rules["no-unknown-event"] = "warn";

    if (userOptions.skipTypeChecking === true) {
        Object.assign(rules, {
            "no-invalid-boolean-binding": "off",
            "no-noncallable-event-binding": "off",
            "no-boolean-in-attribute-binding": "off",
            "no-complex-attribute-binding": "off",
            "no-nullable-attribute-binding": "off",
            "no-incompatible-type-binding": "off",
            "no-incompatible-property-type": "off",
        } satisfies LitAnalyzerRules);
    }

    return rules;
}
