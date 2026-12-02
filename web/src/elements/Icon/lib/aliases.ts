/**
 * Semantic icon names: a vocabulary, such as `ak:copy`, that maps each name to an icon in any
 * registered catalog. Templates name the meaning, and a theme can remap any name to another icon
 * or another icon family.
 *
 * Entries use Iconify's alias format, `{ parent, rotate, hFlip, vFlip, … }`, with one difference.
 * Iconify resolves `parent` inside the alias's own catalog. Here `parent` is a full icon name,
 * `prefix:name`, looked up through the provider registry, which is what lets one vocabulary draw
 * on several catalogs. The catalogs themselves stay as published.
 */
import { type IconProvider, lookupIcon } from "./provider";

import type { IconifyAlias, IconifyIcon } from "@iconify/types";
import { mergeIconData } from "@iconify/utils/lib/icon/merge";

export type IconAliases = Record<string, IconifyAlias>;

/**
 * Serve icons by semantic name.
 *
 * Like an unregistered prefix, a name missing from `aliases`, or an alias that leads back to
 * itself, throws synchronously.
 */
export function aliasProvider(aliases: IconAliases): IconProvider {
    // Alias chains resolve synchronously, so a name met again while resolving is a cycle.
    const resolving = new Set<string>();

    return (name) => {
        // `hasOwn`, because brand overrides arrive as parsed JSON and "constructor" is a valid name.
        const alias = Object.hasOwn(aliases, name) ? aliases[name] : undefined;

        if (!alias) {
            throw new Error(`ak-icon: "${name}" is not in the icon vocabulary.`);
        }

        if (resolving.has(name)) {
            throw new Error(`ak-icon: the icon alias "${name}" leads back to itself.`);
        }

        const { parent, ...transformations } = alias;
        const apply = (icon: IconifyIcon | null) => icon && mergeIconData(icon, transformations);

        resolving.add(name);

        try {
            const result = lookupIcon(parent);

            return result instanceof Promise ? result.then(apply) : apply(result);
        } finally {
            resolving.delete(name);
        }
    };
}
