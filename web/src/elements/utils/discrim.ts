// Types snagged from lodash's `filter` function.

// The Javascript version
export function discrim<S>(data: S[], filter: (s: S) => boolean): [S[], S[]];

// The Typescript version; the typing here allows type guards to do the split correctly.
export function discrim<S, T extends S>(
    data: S[],
    filter: (s: S) => s is T,
): [T[], Exclude<S, T>[]];

export function discrim<S>(data: S[], filter: (s: S) => boolean): [S[], S[]] {
    const [pass, fail]: [S[], S[]] = [[], []];

    for (const item of data) {
        (filter(item) ? pass : fail).push(item);
    }

    return [pass, fail];
}
