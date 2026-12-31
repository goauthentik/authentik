import { createLocaleMatcher } from "@goauthentik/core/locale";

import type * as CronstrueLocaleModule from "cronstrue/dist/i18n/allLocales";

/**
 * The language tag representing a Cronstrue locale.
 */
export type CronstrueLanguageTag = keyof typeof CronstrueLocaleModule;

/**
 * A Cronstrue locale code, and the loader for the module that registers it.
 */
export type CronstrueLocaleEntry = readonly [
    cronLanguageTag: CronstrueLanguageTag,
    load: () => Promise<unknown>,
];

export type CronstrueLocaleRegistry = Readonly<Record<string, CronstrueLocaleEntry | null>>;

/**
 * Maps BCP 47 language tags supported by `ak-crontab` to Cronstrue's locale codes and lazy loaders.
 *
 * @remarks
 *   `null` uses Cronstrue's built-in English locale. The dynamic `import()` paths must remain
 *   string literals so esbuild emits one lazy chunk per language.
 */
export const CronstrueLocaleRecord = {
    "en": null,
    "ar": ["ar", () => import("cronstrue/locales/ar")],
    "bg": ["bg", () => import("cronstrue/locales/bg")],
    "cs": ["cs", () => import("cronstrue/locales/cs")],
    "da": ["da", () => import("cronstrue/locales/da")],
    "de": ["de", () => import("cronstrue/locales/de")],
    "es": ["es", () => import("cronstrue/locales/es")],
    "fi": ["fi", () => import("cronstrue/locales/fi")],
    "fr": ["fr", () => import("cronstrue/locales/fr")],
    "it": ["it", () => import("cronstrue/locales/it")],
    "ja": ["ja", () => import("cronstrue/locales/ja")],
    "ko": ["ko", () => import("cronstrue/locales/ko")],
    "nb": ["nb", () => import("cronstrue/locales/nb")],
    "nl": ["nl", () => import("cronstrue/locales/nl")],
    "pl": ["pl", () => import("cronstrue/locales/pl")],
    "pt-BR": ["pt_BR", () => import("cronstrue/locales/pt_BR")],
    "pt-PT": ["pt_PT", () => import("cronstrue/locales/pt_PT")],
    "ru": ["ru", () => import("cronstrue/locales/ru")],
    "sk": ["sk", () => import("cronstrue/locales/sk")],
    "sv": ["sv", () => import("cronstrue/locales/sv")],
    "tr": ["tr", () => import("cronstrue/locales/tr")],
    "zh-Hans": ["zh_CN", () => import("cronstrue/locales/zh_CN")],
    "zh-Hant": ["zh_TW", () => import("cronstrue/locales/zh_TW")],
} as const satisfies CronstrueLocaleRegistry;

export type CrontabLanguageTag = keyof typeof CronstrueLocaleRecord;

export const crontabLocaleMatcher = createLocaleMatcher<CrontabLanguageTag>({
    supportedLocales: Object.keys(CronstrueLocaleRecord) as CrontabLanguageTag[],
    sourceLocale: "en",
});

export interface CronstrueLocaleLoader<T extends string> {
    /**
     * Match a BCP 47 language tag against this registry's supported keys.
     */
    match(languageTag: string): T | null;
    /**
     * Load the Cronstrue translation for a language once per registry.
     *
     * Failed loads are cleared so subsequent calls can retry.
     *
     * @returns A promise while the translation is loading, or `null` when ready or built-in.
     */
    load(languageTag: string): Promise<void> | null;
    /**
     * Whether the matched translation is loaded (or uses built-in English).
     */
    isReady(languageTag: string): boolean;
    /**
     * Resolve the Cronstrue locale code to pass to `cronstrue.toString()`.
     *
     * Returns `"en"` if no translation exists or the chunk is not yet loaded.
     */
    resolve(languageTag: string): {
        readonly cronstrueLocale: CronstrueLanguageTag;
        readonly languageTag: T;
        readonly fellBack: boolean;
    };
}

/**
 * Create a deduplicating, retryable Cronstrue locale loader for a registry.
 */
export function createCronstrueLocaleLoader<
    R extends CronstrueLocaleRegistry,
    T extends keyof R & string = keyof R & string,
>(registry: R, sourceLocale: T): CronstrueLocaleLoader<T> {
    const matcher = createLocaleMatcher<T>({
        supportedLocales: Object.keys(registry) as T[],
        sourceLocale,
    });

    const readyLocales = new Set<T>();
    const pendingLocales = new Map<T, Promise<void>>();

    function match(languageTag: string): T | null {
        return matcher.match(languageTag);
    }

    function load(languageTag: string): Promise<void> | null {
        const matched = matcher.resolve([languageTag]);
        const entry = registry[matched];

        if (!entry || readyLocales.has(matched)) {
            return null;
        }

        let pending = pendingLocales.get(matched);

        if (!pending) {
            const [, importLocale] = entry;

            let importPromise: Promise<unknown>;

            try {
                importPromise = Promise.resolve(importLocale());
            } catch (error) {
                importPromise = Promise.reject(error);
            }

            pending = importPromise
                .then(() => {
                    readyLocales.add(matched);
                })
                .finally(() => {
                    pendingLocales.delete(matched);
                });

            pendingLocales.set(matched, pending);
        }

        return pending;
    }

    function isReady(languageTag: string): boolean {
        const matched = matcher.resolve([languageTag]);
        const entry = registry[matched];

        return !entry || readyLocales.has(matched);
    }

    function resolve(languageTag: string): {
        readonly cronstrueLocale: CronstrueLanguageTag;
        readonly languageTag: T;
        readonly fellBack: boolean;
    } {
        const matched = matcher.match(languageTag);

        if (!matched) {
            return {
                cronstrueLocale: "en",
                languageTag: sourceLocale,
                fellBack: Boolean(languageTag.trim()),
            };
        }

        const entry = registry[matched];

        if (!entry) {
            return {
                cronstrueLocale: "en",
                languageTag: matched,
                fellBack: false,
            };
        }

        if (!readyLocales.has(matched)) {
            return {
                cronstrueLocale: "en",
                languageTag: sourceLocale,
                fellBack: true,
            };
        }

        return {
            cronstrueLocale: entry[0],
            languageTag: matched,
            fellBack: false,
        };
    }

    return {
        match,
        load,
        isReady,
        resolve,
    };
}

const defaultLoader = createCronstrueLocaleLoader(CronstrueLocaleRecord, "en");

/**
 * Match a BCP 47 language tag to a supported `ak-crontab` language key.
 */
export function matchCrontabLanguage(languageTag: string): CrontabLanguageTag {
    return crontabLocaleMatcher.resolve([languageTag]);
}

/**
 * Load the Cronstrue translation for a language, once per page.
 *
 * @returns A promise while the translation is loading, or `null` once it is ready.
 * @see {@linkcode resolveCronstrueLanguage} for resolving the language tag.
 */
export function loadCronstrueLocale(languageTag: string): Promise<void> | null {
    return defaultLoader.load(languageTag);
}

/**
 * Resolve the Cronstrue language tag for any BCP 47 language tag.
 */
export function resolveCronstrueLanguage(languageTag: string): CronstrueLanguageTag {
    return defaultLoader.resolve(languageTag).cronstrueLocale;
}

/**
 * Resolve the Cronstrue locale and whether it fell back to the component's source language.
 */
export function resolveCronstrueLocaleState(languageTag: string) {
    return defaultLoader.resolve(languageTag);
}
