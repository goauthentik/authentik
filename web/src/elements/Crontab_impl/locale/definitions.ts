import {
    PseudoLanguageTag,
    SourceLanguageTag,
    type TargetLanguageTag,
} from "#common/ui/locale/definitions";

import type * as CronstrueLocaleModule from "cronstrue/dist/i18n/allLocales";

/**
 * The language tag representing a Cronstrue locale.
 */
export type CronstrueLanguageTag = keyof typeof CronstrueLocaleModule;

/**
 * A Cronstrue locale code, and the loader for the module that registers it.
 */
type CronstrueLocaleEntry = [cronLanguageTag: CronstrueLanguageTag, load: () => Promise<unknown>];

/**
 * Maps our language tags to Cronstrue's locale codes and loaders.
 *
 * @remarks
 *   `null` means Cronstrue has no translation, so its built-in English is used. The `import`
 *   paths must be literals, so ESBuild emits one chunk per language.
 */
const CronstrueLocaleRecord: Record<TargetLanguageTag, CronstrueLocaleEntry | null> = {
    [SourceLanguageTag]: null,
    [PseudoLanguageTag]: null,
    "ar": ["ar", () => import("cronstrue/locales/ar")],
    "bg-BG": ["bg", () => import("cronstrue/locales/bg")],
    "bn-BD": null,
    "cs-CZ": ["cs", () => import("cronstrue/locales/cs")],
    "da-DK": ["da", () => import("cronstrue/locales/da")],
    "de-DE": ["de", () => import("cronstrue/locales/de")],
    "es-ES": ["es", () => import("cronstrue/locales/es")],
    "fi-FI": ["fi", () => import("cronstrue/locales/fi")],
    "fr-FR": ["fr", () => import("cronstrue/locales/fr")],
    "it-IT": ["it", () => import("cronstrue/locales/it")],
    "ja-JP": ["ja", () => import("cronstrue/locales/ja")],
    "ko-KR": ["ko", () => import("cronstrue/locales/ko")],
    "lv-LV": null,
    "nb-NO": ["nb", () => import("cronstrue/locales/nb")],
    "nl-NL": ["nl", () => import("cronstrue/locales/nl")],
    "pl-PL": ["pl", () => import("cronstrue/locales/pl")],
    "pt-BR": ["pt_BR", () => import("cronstrue/locales/pt_BR")],
    "ru-RU": ["ru", () => import("cronstrue/locales/ru")],
    "sk-SK": ["sk", () => import("cronstrue/locales/sk")],
    "sv-SE": ["sv", () => import("cronstrue/locales/sv")],
    "tr-TR": ["tr", () => import("cronstrue/locales/tr")],
    "zh-Hans": ["zh_CN", () => import("cronstrue/locales/zh_CN")],
    "zh-Hant": ["zh_TW", () => import("cronstrue/locales/zh_TW")],
};

const readyLocales = new Set<TargetLanguageTag>();
const pendingLocales = new Map<TargetLanguageTag, Promise<void>>();

/**
 * Load the Cronstrue translation for a language, once per page.
 *
 * @returns A promise while the translation is loading, or `null` once it is ready.
 * @see {@linkcode resolveCronstrueLanguage} for resolving the language tag.
 */
export function loadCronstrueLocale(targetLanguage: TargetLanguageTag): Promise<void> | null {
    const entry = CronstrueLocaleRecord[targetLanguage];

    if (!entry || readyLocales.has(targetLanguage)) {
        return null;
    }

    let pending = pendingLocales.get(targetLanguage);

    if (!pending) {
        const [, load] = entry;

        pending = load().then(() => {
            readyLocales.add(targetLanguage);
            pendingLocales.delete(targetLanguage);
        });

        pendingLocales.set(targetLanguage, pending);
    }

    return pending;
}

/**
 * Resolve the Cronstrue language tag for a given target language tag.
 *
 * @param targetLanguageTag The target language tag to resolve.
 *
 * @returns The corresponding Cronstrue language tag, or the source language tag if not found.
 */
export function resolveCronstrueLanguage(
    targetLanguageTag: TargetLanguageTag,
): CronstrueLanguageTag {
    const entry = CronstrueLocaleRecord[targetLanguageTag];

    if (!entry) return SourceLanguageTag;

    return entry[0];
}
