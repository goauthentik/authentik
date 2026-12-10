/**
 * @file Fuzzy "did you mean" lookups.
 */

import didYouMean, { ReturnTypeEnums } from "didyoumean2";

export interface FindBestMatchOptions {
    threshold?: number;
    caseSensitive?: boolean;
}

/**
 * The element whose `name` is closest to `find`, if close enough.
 */
export function findBestMatch<T extends { name: string }>(
    find: string,
    elements: readonly T[],
    { caseSensitive = false, threshold = 0.5 }: FindBestMatchOptions = {},
): T | undefined {
    return (
        didYouMean(find, elements, {
            caseSensitive,
            threshold,
            matchPath: ["name"],
            returnType: ReturnTypeEnums.FIRST_CLOSEST_MATCH,
            trimSpaces: false,
        }) ?? undefined
    );
}

export function findBestStringMatch(
    find: string,
    elements: readonly string[],
    { caseSensitive = true, threshold = 0.5 }: FindBestMatchOptions = {},
): string | undefined {
    return didYouMean(find, elements, { caseSensitive, threshold }) ?? undefined;
}
