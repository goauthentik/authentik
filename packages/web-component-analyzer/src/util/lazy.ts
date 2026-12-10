/**
 * @file Memoized thunks.
 */

const UNSET = Symbol("unset");

/**
 * Wrap a callback so it runs once, on first call.
 */
export function lazy<T>(callback: () => T): () => T {
    let value: T | typeof UNSET = UNSET;

    return () => {
        if (value === UNSET) value = callback();

        return value;
    };
}
