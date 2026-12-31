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

/**
 * Matches BCP 47 language tags against a fixed set of supported locales.
 *
 * Matches in priority order:
 *
 * 1. Exact tag (case-insensitive)
 * 2. Language + script (including Chinese region-to-script inference)
 * 3. Language + region
 * 4. Primary language (including macro-language aliases like `no` -> `nb`)
 *
 * Pseudo-locales (`*-XA`) are only matched when explicitly requested.
 */
export class LocaleMatcher<T extends string> {
    public readonly supportedLocales: readonly T[];
    public readonly sourceLocale: T;

    readonly #exactMatches = new Map<string, T>();
    readonly #parsedLocales: readonly ParsedSupportedLocale<T>[];

    public constructor({ supportedLocales, sourceLocale }: LocaleMatcherOptions<T>) {
        this.supportedLocales = [...supportedLocales];
        this.sourceLocale = sourceLocale;

        this.#parsedLocales = this.supportedLocales.map((tag) => {
            const normalized = normalizeLocaleTag(tag);
            const parsed = safeParseLocale(normalized);

            this.#exactMatches.set(normalized.toLowerCase(), tag);

            if (parsed) {
                this.#exactMatches.set(parsed.baseName.toLowerCase(), tag);
            }

            return {
                tag,
                language: parsed?.language ?? normalized.split("-", 1)[0].toLowerCase(),
                script: parsed?.script,
                region: parsed?.region,
            };
        });
    }

    /**
     * Find the best matching supported locale for a single candidate tag.
     */
    public match(candidate: string): T | null {
        const normalized = normalizeLocaleTag(candidate);

        if (!normalized) {
            return null;
        }

        const parsed = safeParseLocale(normalized);

        const exact =
            this.#exactMatches.get(normalized.toLowerCase()) ??
            this.#exactMatches.get(parsed?.baseName.toLowerCase() ?? "");

        if (exact) {
            return exact;
        }

        const [languagePart, regionPart] = normalized.split("-");
        const language = parsed?.language ?? languagePart.toLowerCase();

        const region =
            parsed?.region ?? (regionPart?.length === 2 ? regionPart.toUpperCase() : null);

        let script = parsed?.script ?? null;

        if (language === "zh") {
            script = parsed ? resolveChineseScript(parsed) : resolveChineseScriptLegacy(normalized);
        }

        const alias = MacroLanguageAliases.get(language);

        return (
            this.#matchLanguage(language, script, region) ??
            (alias ? this.#matchLanguage(alias, script, region) : null)
        );
    }

    /**
     * Find the first candidate that matches a supported locale.
     */
    public find(candidates: Iterable<string>): T | null {
        for (const candidate of candidates) {
            const matched = this.match(candidate);

            if (matched) {
                return matched;
            }
        }

        return null;
    }

    /**
     * Find the best supported locale from candidates, falling back to `sourceLocale`.
     */
    public resolve(candidates: Iterable<string>): T {
        return this.find(candidates) ?? this.sourceLocale;
    }

    /**
     * Type guard checking whether a string is one of the exact supported locale tags.
     */
    public supports(candidate: string): candidate is T {
        return this.supportedLocales.includes(candidate as T);
    }

    #matchLanguage(language: string, script: string | null, region: string | null): T | null {
        const entries = this.#parsedLocales.filter((entry) => {
            return (
                entry.language === language &&
                (entry.region !== PSEUDO_REGION || region === PSEUDO_REGION)
            );
        });

        const byScript = script ? entries.filter((entry) => entry.script === script) : [];

        const matched =
            byScript.find((entry) => entry.region === region) ??
            byScript[0] ??
            (region ? entries.find((entry) => entry.region === region) : null) ??
            entries.find((entry) => !entry.script && !entry.region) ??
            entries[0];

        return matched?.tag ?? null;
    }
}

//#endregion
