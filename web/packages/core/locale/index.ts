/**
 * @file Platform-independent BCP 47 locale parsing and matching primitives.
 */

//#region Han Script Constants

export const HanScriptTag = {
    Simplified: "Hans",
    Traditional: "Hant",
} as const satisfies Record<string, string>;

export type HanScriptTag = (typeof HanScriptTag)[keyof typeof HanScriptTag];

/**
 * Mapping of regions to their conventional script for Chinese.
 *
 * Covers major regions; others fall back to CLDR via `Intl.Locale.maximize`.
 */
export const ZHRegionToHanScript: ReadonlyMap<string, HanScriptTag> = new Map([
    ["TW", HanScriptTag.Traditional], // Taiwan
    ["HK", HanScriptTag.Traditional], // Hong Kong
    ["MO", HanScriptTag.Traditional], // Macau
    ["CN", HanScriptTag.Simplified], // China
    ["SG", HanScriptTag.Simplified], // Singapore
    ["MY", HanScriptTag.Simplified], // Malaysia
]);

/**
 * Resolve a Chinese locale to its preferred script tag.
 *
 * Priority:
 *
 * 1. Explicit script subtag (`zh-Hant`, `zh-Hans`)
 * 2. Known region mapping (`TW`, `HK`, `CN`, etc.)
 * 3. CLDR `maximize()` inference
 * 4. Fallback to Simplified (`Hans`)
 *
 * @see {@linkcode resolveChineseScriptLegacy} for a regex-based fallback.
 */
export function resolveChineseScript(locale: Intl.Locale): HanScriptTag {
    if (locale.script === HanScriptTag.Traditional || locale.script === HanScriptTag.Simplified) {
        return locale.script;
    }

    const scriptViaRegion = locale.region ? ZHRegionToHanScript.get(locale.region) : null;

    if (scriptViaRegion) {
        return scriptViaRegion;
    }

    try {
        const maximized = locale.maximize();

        if (
            maximized.script === HanScriptTag.Traditional ||
            maximized.script === HanScriptTag.Simplified
        ) {
            return maximized.script;
        }
    } catch {
        // maximize() not supported or failed
    }

    return HanScriptTag.Simplified;
}

/**
 * Resolve Chinese script using a regex-based approach when `Intl.Locale` cannot parse the tag.
 *
 * @see {@linkcode resolveChineseScript} to resolve from {@linkcode Intl.Locale}
 */
export function resolveChineseScriptLegacy(candidate: string): HanScriptTag {
    if (/[-_]hant\b/i.test(candidate)) return HanScriptTag.Traditional;

    if (/[-_]hans\b/i.test(candidate)) return HanScriptTag.Simplified;

    if (/[-_](tw|hk|mo)\b/i.test(candidate)) return HanScriptTag.Traditional;

    return HanScriptTag.Simplified;
}

//#endregion

//#region Parsing

const localeCache = new Map<string, Intl.Locale | null>();

/**
 * Normalize a raw locale string by trimming whitespace and replacing POSIX/Django
 * underscores with BCP 47 hyphens.
 */
export function normalizeLocaleTag(candidate: string): string {
    return candidate.trim().replaceAll("_", "-");
}

/**
 * Parse a locale string with caching and fallback for invalid/unsupported locales.
 *
 * Accepts both BCP 47 hyphenated tags (`zh-Hans`) and underscore variants (`zh_Hans`).
 */
export function safeParseLocale(candidate: string): Intl.Locale | null {
    const normalized = normalizeLocaleTag(candidate);

    if (!normalized) {
        return null;
    }

    if (localeCache.has(normalized)) {
        return localeCache.get(normalized)!;
    }

    let locale: Intl.Locale | null = null;

    try {
        locale = new Intl.Locale(normalized);
    } catch {
        // Invalid locale string
    }

    localeCache.set(normalized, locale);

    return locale;
}

//#endregion

//#region Locale Matcher

/**
 * Macro-language aliases mapped to their most common written standard when the
 * macro-language itself is not in the supported set.
 */
const MacroLanguageAliases: ReadonlyMap<string, string> = new Map([
    ["no", "nb"],
    ["nn", "nb"],
]);

const PSEUDO_REGION = "XA";

interface ParsedSupportedLocale<T extends string> {
    readonly tag: T;
    readonly language: string;
    readonly script?: string;
    readonly region?: string;
}

export interface LocaleMatcherOptions<T extends string> {
    readonly supportedLocales: readonly T[];
    readonly sourceLocale: T;
}

export interface LocaleMatcher<T extends string> {
    readonly supportedLocales: readonly T[];
    readonly sourceLocale: T;
    /**
     * Find the best matching supported locale for a single candidate tag.
     */
    match(candidate: string): T | null;
    /**
     * Find the first candidate that matches a supported locale.
     */
    find(candidates: Iterable<string>): T | null;
    /**
     * Find the best supported locale from candidates, falling back to `sourceLocale`.
     */
    resolve(candidates: Iterable<string>): T;
    /**
     * Type guard checking whether a string is one of the exact supported locale tags.
     */
    supports(candidate: string): candidate is T;
}

/**
 * Create a reusable locale matcher for a fixed set of supported BCP 47 locale tags.
 *
 * Matches in priority order:
 *
 * 1. Exact canonical tag match (case-insensitive)
 * 2. Language + script match (including Chinese region-to-script inference)
 * 3. Language + region match
 * 4. Primary language match (including macro-language aliases like `no` -> `nb`)
 *
 * Private-use pseudo-locales (`*-XA`) are only matched when explicitly requested.
 */
export function createLocaleMatcher<T extends string>(
    options: LocaleMatcherOptions<T>,
): LocaleMatcher<T> {
    const supportedLocales = [...options.supportedLocales];
    const { sourceLocale } = options;

    const supportedSet = new Set<string>(supportedLocales);
    const exactByLower = new Map<string, T>();
    const parsedSupported: ParsedSupportedLocale<T>[] = [];

    for (const tag of supportedLocales) {
        const normalized = normalizeLocaleTag(tag);
        const parsed = safeParseLocale(normalized);

        exactByLower.set(normalized.toLowerCase(), tag);

        if (parsed) {
            exactByLower.set(parsed.baseName.toLowerCase(), tag);
        }

        const parts = normalized.split("-");

        parsedSupported.push({
            tag,
            language: parsed?.language ?? (parts[0] ?? normalized).toLowerCase(),
            script: parsed?.script,
            region: parsed?.region,
        });
    }

    function match(candidate: string): T | null {
        const normalized = normalizeLocaleTag(candidate);

        if (!normalized) {
            return null;
        }

        const parsed = safeParseLocale(normalized);

        // 1. Exact canonical match (handles `en-XA`, `pt-BR`, `zh-Hans`, etc.)
        const exact =
            exactByLower.get(normalized.toLowerCase()) ??
            (parsed ? exactByLower.get(parsed.baseName.toLowerCase()) : undefined);

        if (exact) {
            return exact;
        }

        const parts = normalized.split("-");
        const rawLanguage = (parsed?.language ?? parts[0] ?? normalized).toLowerCase();

        const region =
            parsed?.region ?? (parts[1]?.length === 2 ? parts[1].toUpperCase() : undefined);

        const requestedPseudo = region === PSEUDO_REGION;

        const eligible = parsedSupported.filter(
            (entry) => requestedPseudo || entry.region !== PSEUDO_REGION,
        );

        // 2. Chinese Han script matching (`zh-TW` -> `zh-Hant`, `zh-SG` -> `zh-Hans`, etc.)
        if (rawLanguage === "zh") {
            const script = parsed
                ? resolveChineseScript(parsed)
                : resolveChineseScriptLegacy(normalized);

            const byScript =
                eligible.find(
                    (entry) =>
                        entry.language === "zh" &&
                        entry.script === script &&
                        (!region || entry.region === region),
                ) ?? eligible.find((entry) => entry.language === "zh" && entry.script === script);

            if (byScript) {
                return byScript.tag;
            }
        }

        const languagesToTry = [rawLanguage];
        const alias = MacroLanguageAliases.get(rawLanguage);

        if (alias) {
            languagesToTry.push(alias);
        }

        for (const language of languagesToTry) {
            // 3. Explicit script match
            if (parsed?.script) {
                const byScript =
                    eligible.find(
                        (entry) =>
                            entry.language === language &&
                            entry.script === parsed.script &&
                            (!region || entry.region === region),
                    ) ??
                    eligible.find(
                        (entry) => entry.language === language && entry.script === parsed.script,
                    );

                if (byScript) {
                    return byScript.tag;
                }
            }

            // 4. Language + region match
            if (region) {
                const byRegion = eligible.find(
                    (entry) => entry.language === language && entry.region === region,
                );

                if (byRegion) {
                    return byRegion.tag;
                }
            }

            // 5. Primary language match (prefer entries without a region or script over regional variants)
            const bareLanguage = eligible.find(
                (entry) => entry.language === language && !entry.script && !entry.region,
            );

            if (bareLanguage) {
                return bareLanguage.tag;
            }

            const anyLanguage = eligible.find((entry) => entry.language === language);

            if (anyLanguage) {
                return anyLanguage.tag;
            }
        }

        return null;
    }

    function find(candidates: Iterable<string>): T | null {
        for (const candidate of candidates) {
            const matched = match(candidate);

            if (matched) {
                return matched;
            }
        }

        return null;
    }

    function resolve(candidates: Iterable<string>): T {
        return find(candidates) ?? sourceLocale;
    }

    function supports(candidate: string): candidate is T {
        return supportedSet.has(candidate);
    }

    return {
        supportedLocales,
        sourceLocale,
        match,
        find,
        resolve,
        supports,
    };
}

//#endregion
