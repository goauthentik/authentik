/**
 * @file DOM and browser language discovery utilities.
 */

import { safeParseLocale } from "#locale";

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
 * Returns `undefined` when unavailable (e.g. outside a browser) or malformed, so callers
 * passing it to `Intl.*` constructors safely fall back to the runtime default.
 */
export function getDocumentLocale(ownerDocument?: Document | null): string | undefined {
    const lang = (ownerDocument ?? globalThis.document)?.documentElement?.lang;

    if (!lang) {
        return undefined;
    }

    const parsed = safeParseLocale(lang);

    return parsed ? parsed.toString() : undefined;
}

/**
 * Resolve the effective BCP 47 language tag for an element.
 *
 * Precedence:
 *
 * 1. Nearest `lang` attribute on the element or its shadow-crossing ancestors.
 *
 *    - An explicit empty `lang=""` stops inheritance per HTML semantics and returns `fallback` rather
 *      than falling through to outer ancestors or browser preferences.
 *    - A malformed non-empty `lang` value is skipped in favor of browser preferences.
 * 2. Browser language preferences from `host.ownerDocument.defaultView?.navigator`.
 * 3. `fallback` (or the runtime's `Intl.DateTimeFormat` locale if `fallback` is empty).
 */
export function resolveElementLanguage(host: Element, fallback = ""): string {
    const inherited = getInheritedLanguage(host);

    if (inherited === "") {
        return fallback;
    }

    if (inherited !== null) {
        const parsed = safeParseLocale(inherited);

        if (parsed) {
            return parsed.toString();
        }
    }

    for (const tag of getBrowserLanguages(host.ownerDocument)) {
        const parsed = safeParseLocale(tag);

        if (parsed) {
            return parsed.toString();
        }
    }

    return fallback || Intl.DateTimeFormat().resolvedOptions().locale;
}
