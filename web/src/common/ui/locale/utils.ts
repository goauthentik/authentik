import { allLocales, sourceLocale as SourceLanguageTag } from "../../../locale-codes.js";

import { TargetLanguageTag } from "#common/ui/locale/definitions";

import { createLocaleMatcher, safeParseLocale } from "@goauthentik/core/locale";

export { safeParseLocale };

//#region Locale Matching

export const authentikLocaleMatcher = createLocaleMatcher<TargetLanguageTag>({
    supportedLocales: allLocales,
    sourceLocale: SourceLanguageTag,
});

/**
 * Find the best matching supported locale for a given locale string.
 */
export function getBestMatchLocale(candidate: string): TargetLanguageTag | null {
    return authentikLocaleMatcher.match(candidate);
}

/**
 * Find the first supported locale from a list of candidates.
 *
 * @param candidates An array of locale strings to check.
 *
 * @returns The first supported locale code, or null if none found.
 */
export function findSupportedLocale(candidates: Iterable<string>): TargetLanguageTag | null {
    return authentikLocaleMatcher.find(candidates);
}

//#endregion

//#region Type Guards

/**
 * Predicate to determine if a given language tag is a supported locale target.
 *
 * @param languageTagHint The language tag to check.
 */
export function isTargetLanguageTag(
    languageTagHint: Intl.UnicodeBCP47LocaleIdentifier,
): languageTagHint is TargetLanguageTag {
    return authentikLocaleMatcher.supports(languageTagHint);
}

//#endregion

//#region Auto-Detection

/**
 * Auto-detect the best locale to use from several sources.
 *
 * @remarks
 *   The persisted preference is not read here: it lives in the Django language cookie, which the
 *   server reads to produce the locale hint. See {@link persistLocale}.
 *   The order of precedence is:
 *
 *   1. A `locale` URL parameter (a dev/test override; the server honors the same parameter when
 *      rendering the shell, so client and server cannot disagree)
 *   2. The server-context locale hint.
 *   3. The browser's navigator language (only relevant on a first anonymous visit, when the server had
 *      nothing persisted to resolve from)
 *   4. A provided fallback locale code
 *   5. The source locale (English)
 * @param languageTagHint An optional locale code hint.
 * @param fallbackLanguageTag An optional fallback locale code.
 *
 * @returns The best-matching supported locale code.
 */
export function autoDetectLanguage(
    languageTagHint?: Intl.UnicodeBCP47LocaleIdentifier | null,
    fallbackLanguageTag?: Intl.UnicodeBCP47LocaleIdentifier | null,
): TargetLanguageTag {
    let localeParam: string | null = null;

    if (self.location) {
        const searchParam = new URLSearchParams(self.location.search);

        localeParam = searchParam.get("locale");
    }

    const candidates = [
        localeParam,
        languageTagHint,
        ...(self.navigator?.languages || []),
        fallbackLanguageTag,
    ].filter((item): item is string => !!item);

    const firstSupportedLocale = findSupportedLocale(candidates);

    if (!firstSupportedLocale) {
        console.debug(`authentik/locale: Falling back to source locale`, {
            SourceLanguageTag,
            languageTagHint,
            fallbackLanguageTag,
            candidates,
        });

        return SourceLanguageTag;
    }

    return firstSupportedLocale;
}

/**
 * Given a locale code, format it for use in an `Accept-Language` header.
 */
export function formatAcceptLanguageHeader(languageTag: Intl.UnicodeBCP47LocaleIdentifier): string {
    const [preferredLanguageTag, ...languageTags] = new Set([
        languageTag,
        ...(self.navigator?.languages || []),
        SourceLanguageTag,
        "*",
    ]);

    const fallbackCount = languageTags.length;

    return [
        preferredLanguageTag,
        ...languageTags.map((tag, idx) => {
            const weight = ((fallbackCount - idx) / (fallbackCount + 1)).toFixed(
                fallbackCount > 9 ? 2 : 1,
            );

            return `${tag};q=${weight}`;
        }),
    ].join(", ");
}
