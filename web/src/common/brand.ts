/**
 * Utilities for injecting and managing the authentik brand.
 */

import { refreshServerContext } from "#common/global";
import { staticURL } from "#common/urls";

import { CurrentBrand, CurrentBrandToJSON, FooterLinkToJSON, UiThemeEnum } from "@goauthentik/api";
import { ServerContextMeta } from "@goauthentik/core/document";
import { createJSONScriptElement, injectOrSwap } from "@goauthentik/core/document/browser";

import type { IconifyAlias } from "@iconify/types";

export type InjectableCurrentBrand = Partial<CurrentBrand>;

/**
 * The brand an unconfigured instance would render.
 */
export const DefaultCurrentBrand: CurrentBrand = {
    matchedDomain: "",
    brandingTitle: "authentik",
    brandingLogo: "",
    brandingLogoThemedUrls: null,
    brandingFavicon: "",
    brandingFaviconThemedUrls: null,
    brandingCustomCss: "",
    brandingMapTiles: "",
    uiFooterLinks: [],
    uiTheme: UiThemeEnum.Automatic,
    uiIconCatalogs: {},
    uiIconAliases: {},
    defaultLocale: "",
    flags: {
        flowsContinuousLogin: false,
    },
};

/**
 * The icon catalog URL for each `ak-icon` prefix: the Font Awesome catalogs authentik ships
 * (copied from `@iconify-json/fa7-*` by `scripts/build-assets.ts`), with the brand's own catalogs
 * replacing them prefix by prefix.
 */
export function brandIconCatalogs(brand: CurrentBrand): Record<string, string> {
    return {
        "fa7-solid": staticURL("/static/dist/assets/icon-catalogs/fa7-solid.json"),
        "fa7-regular": staticURL("/static/dist/assets/icon-catalogs/fa7-regular.json"),
        "fa7-brands": staticURL("/static/dist/assets/icon-catalogs/fa7-brands.json"),
        ...brand.uiIconCatalogs,
    };
}

/**
 * The prefix of authentik's semantic icon vocabulary. Templates use `ak:<name>` and never name an
 * icon family directly.
 */
export const IconVocabularyPrefix = "ak";

/**
 * authentik's semantic icon vocabulary: each name's icon, in Iconify's alias format with a full
 * `prefix:name` parent, such as `copy: { parent: "fa7-solid:copy" }`.
 */
export const DefaultIconAliases: Record<string, IconifyAlias> = {};

/**
 * The icon vocabulary with the brand's overrides, which name an icon (`prefix:name`) for any
 * semantic name.
 */
export function brandIconAliases(brand: CurrentBrand): Record<string, IconifyAlias> {
    const overrides = Object.entries(brand.uiIconAliases ?? {}).map(
        ([name, parent]) => [name, { parent }] as const,
    );

    return { ...DefaultIconAliases, ...Object.fromEntries(overrides) };
}

/**
 * Inject the brand the server would render into the document.
 */
export function injectBrand(overrides: InjectableCurrentBrand = {}): void {
    const brand: CurrentBrand = { ...DefaultCurrentBrand, ...overrides };

    // The generated serializer skips read-only fields, which the server still renders.
    const data = {
        ...CurrentBrandToJSON(brand),
        ui_footer_links: brand.uiFooterLinks.map(FooterLinkToJSON),
        ui_theme: brand.uiTheme,
        ui_icon_catalogs: brand.uiIconCatalogs,
        ui_icon_aliases: brand.uiIconAliases,
        default_locale: brand.defaultLocale,
    };

    injectOrSwap(createJSONScriptElement(data, ServerContextMeta.Brand));

    refreshServerContext();
}
