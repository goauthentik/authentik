import { PropertyDeclaration } from "lit";

/**
 * A helper function for Lit's `hasChanged` property option to detect previous values.
 *
 * This is particularly useful when a property binding is used, and you want to
 * avoid triggering updates on initial assignment.
 */
export function ifPreviousValue<T = unknown>(this: unknown, value: T, oldValue: T): boolean {
    return !!(typeof oldValue !== "undefined" && oldValue !== value);
}

/**
 * A default property declaration for properties that are only bound via JavaScript
 * and should not reflect to attributes or serialize from HTML.
 */
export const onlyBinding: PropertyDeclaration<unknown> = {
    attribute: false,
    useDefault: true,
};

/**
 * A property declaration for JS-only bindings that skip scheduling an update on
 * initial assignment (when the previous value is `undefined`).
 */
export const subsequentBinding: PropertyDeclaration<unknown> = {
    ...onlyBinding,
    hasChanged: ifPreviousValue,
};

export const dateProperty: PropertyDeclaration<Date | null> = {
    attribute: false,
    hasChanged(value, previousValue) {
        if (value instanceof Date && previousValue instanceof Date) {
            return !Object.is(value.getTime(), previousValue.getTime());
        }

        return value !== previousValue;
    },
};
