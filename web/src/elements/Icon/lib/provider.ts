import type { IconifyIcon } from "@iconify/types";
import { stringToIcon } from "@iconify/utils/lib/icon/name";

/**
 * Total type of IconifyIcon:
 *
 * interface IconifyIcon {
 * body: string;
 *
 *       // From IconifyDimensions
 *     left?: number;
 *     top?: number;
 *     width?: number;
 *     height?: number;
 *
 *       // From IconifyTransformations
 *     hFlip?: boolean;
 *     vflip?: boolean;
 *     rotate?: number;
 *
 * }
 *
 * interface IconifyAlias {
 * parent: string;
 *
 *       // From IconifyDimensions
 *     left?: number;
 *     top?: number;
 *     width?: number;
 *     height?: number;
 *
 *       // From IconifyTransformations
 *     hFlip?: boolean;
 *     vflip?: boolean;
 *     rotate?: number;
 *
 * }
 */

/**
 * Looks up one icon by name (the part after the prefix). Returns `null` when the catalog has no
 * such icon. A provider may answer synchronously, such as from a catalog already in memory, or
 * asynchronously.
 */
export type IconProvider = (name: string) => IconifyIcon | null | Promise<IconifyIcon | null>;

const providers = new Map<string, IconProvider>();

/**
 * Make `provider` the source of every icon named `prefix:…`, replacing any earlier provider for
 * that prefix. Icons already rendered keep what they rendered.
 */
export function registerIconProvider(prefix: string, provider: IconProvider): void {
    providers.set(prefix, provider);
}

/**
 * Look up an icon by its full name, `prefix:name` (or Iconify's `prefix-name` shorthand).
 *
 * @throws {TypeError} When `value` is not a prefixed icon name.
 * @throws {Error} When no provider is registered for the prefix.
 */

export function lookupIcon(value: string) {
    // `allowSimpleName` is off: a bare "home" has no prefix, so no provider could answer for it.
    const name = stringToIcon(value, true, false);

    // Iconify's `@provider:prefix:name` form names an API host. There are no API hosts here.
    if (!name || name.provider) {
        throw new TypeError(`ak-icon: "${value}" is not an icon name; expected "prefix:name".`);
    }

    const provider = providers.get(name.prefix);

    if (!provider) {
        throw new Error(`ak-icon: no icon provider is registered for the prefix "${name.prefix}".`);
    }

    return provider(name.name);
}
