/**
 * Icon providers backed by Iconify icon catalogs (the `IconifyJSON` format).
 *
 * A catalog holds a whole icon set: one prefix, its icons, and its aliases. These providers resolve
 * aliases and transformations with `@iconify/utils`, the same code Iconify's API runs.
 */
import { type IconProvider, registerIconProvider } from "./provider";

import type { IconifyJSON } from "@iconify/types";
import { getIconData } from "@iconify/utils/lib/icon-set/get-icon";
import { quicklyValidateIconSet } from "@iconify/utils/lib/icon-set/validate-basic";

/**
 * Serve icons from a catalog already in memory, such as one bundled with the build.
 */
export function catalogProvider(catalog: IconifyJSON): IconProvider {
    return (name) => getIconData(catalog, name);
}

/**
 * Serve icons from a catalog fetched from `url`. The catalog is fetched once, on the first icon
 * requested, and shared by every icon after it.
 */
export function catalogURLProvider(url: string | URL): IconProvider {
    let catalog: Promise<IconifyJSON> | null = null;

    async function load() {
        const response = await fetch(url);

        if (!response.ok) {
            throw new Error(
                `ak-icon: fetching the icon catalog ${url} failed (${response.status}).`,
            );
        }

        const data = quicklyValidateIconSet(await response.json());

        if (!data) {
            throw new TypeError(`ak-icon: ${url} is not an Iconify icon catalog.`);
        }

        return data;
    }

    return async (name) => {
        // Forget a failed load so the next icon retries it.
        catalog ??= load().catch((error: unknown) => {
            catalog = null;
            throw error;
        });

        return getIconData(await catalog, name);
    };
}

const registeredURLs = new Map<string, string>();

/**
 * Register a URL catalog for each `prefix → URL` entry, such as a brand's `uiIconCatalogs`. A
 * prefix whose URL has not changed keeps its provider, and with it the catalog already loaded.
 *
 * shortcut: a prefix dropped from `catalogs` keeps its provider until the page reloads; add
 * unregistering if brands start changing catalogs without a reload.
 */
export function registerIconCatalogs(catalogs: Record<string, string>): void {
    for (const [prefix, url] of Object.entries(catalogs)) {
        if (registeredURLs.get(prefix) === url) continue;

        registeredURLs.set(prefix, url);
        registerIconProvider(prefix, catalogURLProvider(url));
    }
}
