/**
 * @file Types written as text, and type relaxing for inferred JavaScript members.
 */

import type { HintType, MemberType } from "#model";
import { isHintType } from "#model";
import { unwrapChecker } from "#util/checker";

import { type Checker, SymbolFlags, type Type, TypeFlags } from "typescript/sync";

export interface TypeContext {
    checker: Checker;
}

const libTypeCache = new WeakMap<Checker, Map<string, Type | undefined>>();

/**
 * A global interface type by name, such as `MouseEvent`.
 */
export function getLibTypeWithName(name: string, context: TypeContext): Type | undefined {
    const checker = unwrapChecker(context.checker);
    let cache = libTypeCache.get(checker);

    if (!cache) {
        cache = new Map();
        libTypeCache.set(checker, cache);
    }

    if (cache.has(name)) return cache.get(name);

    const symbol = /^[A-Za-z_$][\w$]*$/.test(name)
        ? checker.resolveName(name, SymbolFlags.Interface, undefined, false)
        : undefined;
    const type = symbol ? checker.getDeclaredTypeOfSymbol(symbol) : undefined;

    cache.set(name, type);

    return type;
}

const ANY: HintType = { kind: "any" };

/**
 * Parse a JSDoc type expression. Unknown names become `any`.
 *
 * @see http://usejsdoc.org/tags-type.html
 */
export function parseJsDocTypeExpression(text: string, context: TypeContext): MemberType {
    switch (text.toLowerCase()) {
        case "undefined":
        case "null":
        case "string":
        case "number":
        case "boolean":
        case "object":
        case "any":
            return { kind: text.toLowerCase() as "any" };
        case "*":
            return ANY;
        case "array":
            return { kind: "array", element: ANY };
    }

    if (text !== text.trim()) return parseJsDocTypeExpression(text.trim(), context);

    // `{on|off}` reads as `"on"|"off"`
    if (text.includes("|")) {
        return {
            kind: "union",
            types: text.split("|").map((part): HintType => {
                const type = parseJsDocTypeExpression(part, context);

                if (!isHintType(type)) return ANY;

                return type.kind === "any" ? { kind: "literal", value: part } : type;
            }),
        };
    }

    // `?number`, `!number`, `...number`
    const prefix = text.match(/^(\?|!|(\.\.\.))(.+)$/);

    if (prefix) {
        const type = parseJsDocTypeExpression(prefix[3]!, context);

        switch (prefix[1]) {
            case "?":
                return isHintType(type) ? { kind: "union", types: [{ kind: "null" }, type] } : type;
            case "!":
                return type;
            default:
                return { kind: "array", element: isHintType(type) ? type : ANY };
        }
    }

    const parenthesized = text.match(/^\((.+)\)$/);

    if (parenthesized) return parseJsDocTypeExpression(parenthesized[1]!, context);

    const stringLiteral = text.match(/^["'](.+)["']$/);

    if (stringLiteral) return { kind: "literal", value: stringLiteral[1]! };

    const array = text.match(/^\[(.+)]$/);

    if (array) {
        const element = parseJsDocTypeExpression(array[1]!, context);

        return { kind: "array", element: isHintType(element) ? element : ANY };
    }

    // Type arguments cannot be applied through the API, so `CustomEvent<string>` becomes `CustomEvent`.
    const generic = text.match(/^(.*)<(.*)>$/);

    if (generic) return parseJsDocTypeExpression(generic[1]!, context);

    return getLibTypeWithName(text, context) ?? ANY;
}

/**
 * Widen literal types so inferred JavaScript members read `string` rather than `"foo"`.
 */
export function relaxType(type: Type, { checker }: TypeContext): MemberType {
    if (type.flags & (TypeFlags.Null | TypeFlags.Undefined)) return ANY;

    return checker.getBaseTypeOfLiteralType(type);
}
