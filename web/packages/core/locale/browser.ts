/**
 * @file DOM and browser language discovery utilities.
 */

import { type LocaleMatcher, safeParseLocale } from "#locale";

/**
 * Cross-realm check for whether a node is a {@linkcode ShadowRoot}.
 *
 * Checking `"host" in node` alone is too broad because detached `<a>` and `<area>`
 * elements also have a string-valued `host` property; requiring `DOCUMENT_FRAGMENT_NODE`
 * narrows it to shadow roots safely across realms.
 */
function isShadowRoot(node: Node): node is ShadowRoot {
    return node.nodeType === Node.DOCUMENT_FRAGMENT_NODE && "host" in node;
}

/**
 * Resolve the nearest declared `lang` attribute on an element or its ancestors,
 * crossing shadow boundaries.
 *
 * Follows HTML language determination semantics:
 *
 * - Returns a non-empty string when a language is declared.
 * - Returns `""` when the nearest `lang` attribute is explicitly empty, which stops inheritance from
 *   outer ancestors.
 * - Returns `null` when neither the element nor any ancestor declares `lang`.
 */
export function getInheritedLanguage(element: Element | null): string | null {
    let current = element;

    while (current) {
        const ancestor = current.closest("[lang]");

        if (ancestor) {
            return ancestor.getAttribute("lang");
        }

        const root = current.getRootNode();

        current = isShadowRoot(root) ? root.host : null;
    }

    return null;
}

/**
 * Collect ordered browser language preferences from the element's document window
 * (or `globalThis`), deduplicated and filtered to non-empty tags.
 */
export function getBrowserLanguages(ownerDocument?: Document | null): string[] {
    const view = ownerDocument?.defaultView ?? globalThis;
    const nav = view?.navigator;

    const raw = [
        ...(nav?.languages ?? []),
        nav?.language,
        Intl.DateTimeFormat().resolvedOptions().locale,
    ];

    const seen = new Set<string>();

    for (const tag of raw) {
        if (tag) {
            seen.add(tag);
        }
    }

    return [...seen];
}

/**
 * Read and canonicalize the document root's `lang` attribute, if present and valid.
 *
 * Returns `null` when unavailable (e.g. outside a browser) or malformed.
 */
export function getDocumentLocale(ownerDocument?: Document | null): string | null {
    const lang = (ownerDocument ?? globalThis.document)?.documentElement?.lang;

    if (!lang) {
        return null;
    }

    const parsed = safeParseLocale(lang);

    return parsed ? parsed.toString() : null;
}

/**
 * The browser's regional variant of a language, such as `en-GB` for `en`.
 *
 * Dates and times use it to follow the visitor's regional conventions in the page's language.
 *
 * @param languageTag The language to match. Defaults to the document's language.
 *
 * @returns The given language when the browser has no regional variant of it, or `null` when
 *   no language is available.
 */
export function getRegionalLocale(languageTag: string): string;
export function getRegionalLocale(languageTag?: string | null): string | null;

export function getRegionalLocale(languageTag: string | null = getDocumentLocale()): string | null {
    const target = languageTag ? safeParseLocale(languageTag)?.maximize() : null;

    if (!target) {
        return languageTag;
    }

    const regional = getBrowserLanguages().find((tag) => {
        const candidate = safeParseLocale(tag);

        return (
            candidate?.region &&
            candidate.language === target.language &&
            candidate.maximize().script === target.script
        );
    });

    return regional ?? languageTag;
}

/**
 * Collect declared `lang` attributes walking up the element and its shadow-crossing ancestors.
 *
 * Stops immediately when an explicit empty `lang=""` is encountered (`stopped: true`),
 * matching HTML language determination semantics so outer ancestors and browser preferences
 * are not consulted past an explicit reset.
 */
export function getInheritedLanguages(element: Element | null): {
    tags: string[];
    stopped: boolean;
} {
    const tags: string[] = [];
    let current = element;

    while (current) {
        const ancestor = current.closest("[lang]");

        if (ancestor) {
            const lang = ancestor.getAttribute("lang") ?? "";

            if (lang === "") {
                return { tags, stopped: true };
            }

            tags.push(lang);

            if (ancestor.parentElement) {
                current = ancestor.parentElement;

                continue;
            }

            const root = ancestor.getRootNode();
            current = isShadowRoot(root) ? root.host : null;

            continue;
        }

        const root = current.getRootNode();

        current = isShadowRoot(root) ? root.host : null;
    }

    return { tags, stopped: false };
}

/**
 * Check whether the runtime's `Intl` implementation ships CLDR data for a canonical BCP 47 tag.
 */
function isIntlSupportedLocale(tag: string): boolean {
    try {
        return Intl.DateTimeFormat.supportedLocalesOf([tag]).length > 0;
    } catch {
        return false;
    }
}

/**
 * Resolve the effective language tag for an element against a closed {@linkcode LocaleMatcher}.
 *
 * Walks shadow-crossing ancestor `lang` attributes, then browser language preferences
 * (unless an explicit empty `lang=""` stopped inheritance), returning the first match
 * or `matcher.sourceLocale`.
 */
export function resolveElementLanguage<T extends string>(
    host: Element,
    matcher: LocaleMatcher<T>,
): T;

/**
 * Resolve the effective `Intl`-supported BCP 47 language tag for an element.
 *
 * Precedence:
 *
 * 1. Declared `lang` attributes on the element and its shadow-crossing ancestors (nearest first).
 *
 *    - An explicit empty `lang=""` stops inheritance per HTML semantics and prevents falling through to
 *      outer ancestors or browser preferences.
 *    - Malformed or runtime-unsupported tags (e.g. `tlh`, `lzh`) are skipped in favor of outer ancestors
 *      and browser preferences.
 * 2. Browser language preferences from `host.ownerDocument.defaultView?.navigator`.
 * 3. `fallback` (or the runtime's `Intl.DateTimeFormat` locale if `fallback` is empty).
 */
export function resolveElementLanguage(
    host: Element,
    fallback?: Intl.UnicodeBCP47LocaleIdentifier,
): Intl.UnicodeBCP47LocaleIdentifier;

export function resolveElementLanguage<T extends string>(
    host: Element,
    fallbackOrMatcher: Intl.UnicodeBCP47LocaleIdentifier | LocaleMatcher<T> = "",
): T | Intl.UnicodeBCP47LocaleIdentifier {
    const { tags, stopped } = getInheritedLanguages(host);
    const candidates = stopped ? tags : [...tags, ...getBrowserLanguages(host.ownerDocument)];

    if (typeof fallbackOrMatcher !== "string") {
        return fallbackOrMatcher.resolve(candidates);
    }

    for (const tag of candidates) {
        const parsed = safeParseLocale(tag);

        if (!parsed) {
            continue;
        }

        const canonical = parsed.toString();

        if (isIntlSupportedLocale(canonical)) {
            return canonical;
        }
    }

    return fallbackOrMatcher || Intl.DateTimeFormat().resolvedOptions().locale;
}
