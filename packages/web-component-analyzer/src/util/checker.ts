/**
 * @file A checker reference that follows program updates, and thunks memoized per checker.
 */

import type { Checker } from "typescript/sync";

const TARGET = Symbol("checker");

/**
 * A stand-in that forwards every call to the checker `read` returns at call time.
 */
export function createCheckerView(read: () => Checker): Checker {
    return new Proxy({} as Checker, {
        get(_, property) {
            const checker = read();

            if (property === TARGET) return checker;

            const value: unknown = Reflect.get(checker, property, checker);

            return typeof value === "function" ? value.bind(checker) : value;
        },
    });
}

/**
 * The checker behind a view, or the checker itself.
 */
export function unwrapChecker(checker: Checker): Checker {
    return (checker as Checker & { [TARGET]?: Checker })[TARGET] ?? checker;
}

/**
 * Wrap a callback reading from `checker` so it runs once per underlying checker.
 */
export function lazyChecked<T>(checker: Checker, callback: () => T): () => T {
    let memo: { checker: Checker; value: T } | undefined;

    return () => {
        const current = unwrapChecker(checker);

        if (memo?.checker !== current) memo = { checker: current, value: callback() };

        return memo.value;
    };
}
