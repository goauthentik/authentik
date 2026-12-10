/**
 * @file String helpers.
 */

export function camelToDashCase(value: string): string {
    return value.replace(/[A-Z]/g, (match) => `-${match.toLowerCase()}`);
}

/**
 * Names starting with `_` or `#` are treated as private.
 */
export function isNamePrivate(name: string): boolean {
    return name.startsWith("_") || name.startsWith("#");
}
