/**
 * @file Assignability between checker types and text-derived hint types.
 *   The TS 7 checker answers `isTypeAssignableTo` for real types but cannot build
 *   types from text or apply attribute string coercion. Both sides are split into
 *   union constituents, hints are materialized as checker types where possible,
 *   and each pair is decided by the checker.
 */

import { isHintType, type HintType, type MemberType } from "@goauthentik/web-component-analyzer";

import { TypeFlags, type Checker, type Type } from "typescript/sync";

/**
 * A union whose members may mix checker types and hints, e.g. a checker union
 * with `undefined` filtered out.
 */
export interface MixedUnion {
    kind: "union";
    types: readonly BindingType[];
}

export type BindingType = MemberType | MixedUnion;

export function isCheckerType(type: BindingType | Type | HintType): type is Type {
    return !isHintType(type as MemberType);
}

/**
 * Splits a type into its union members. Hint arrays and objects have no
 * checker equivalent and are returned as hints.
 */
export function constituents(checker: Checker, type: BindingType): (Type | HintType)[] {
    if (!isCheckerType(type)) {
        if (type.kind === "union")
            return type.types.flatMap((member) => constituents(checker, member));

        return [materialize(checker, type) ?? type];
    }

    if (type.isUnionType()) return [...type.getTypes()];

    return [type];
}

function materialize(checker: Checker, hint: HintType): Type | undefined {
    switch (hint.kind) {
        case "any":
            return checker.getAnyType();
        case "unknown":
            return checker.getUnknownType();
        case "string":
            return checker.getStringType();
        case "number":
            return checker.getNumberType();
        case "boolean":
            return checker.getBooleanType();
        case "bigint":
            return checker.getBigIntType();
        case "null":
            return checker.getNullType();
        case "undefined":
            return checker.getUndefinedType();
        case "literal":
            if (typeof hint.value === "string") return checker.getStringLiteralType(hint.value);
            if (typeof hint.value === "number") return checker.getNumberLiteralType(hint.value);
            return hint.value ? checker.getTrueType() : checker.getFalseType();
        default:
            return undefined;
    }
}

function isLoose(type: Type | HintType): boolean {
    if (isHintType(type)) return type.kind === "any" || type.kind === "unknown";

    return (type.flags & (TypeFlags.Any | TypeFlags.Unknown | TypeFlags.TypeParameter)) !== 0;
}

function hintAccepts(target: HintType, source: Type | HintType): boolean {
    if (isHintType(source)) return target.kind === source.kind || target.kind === "object";

    switch (target.kind) {
        case "array":
            return source.isTypeReference() || isLoose(source);
        case "object":
            return source.isObjectType() || isLoose(source);
        default:
            return false;
    }
}

function constituentAssignable(
    checker: Checker,
    source: Type | HintType,
    targets: (Type | HintType)[],
): boolean {
    if (isLoose(source)) return true;

    return targets.some((target) => {
        if (isLoose(target)) return true;
        if (isHintType(target)) return hintAccepts(target, source);
        if (isHintType(source)) return false;

        return checker.isTypeAssignableTo(source, target);
    });
}

export type ConstituentCheck = (
    checker: Checker,
    source: Type | HintType,
    targets: (Type | HintType)[],
) => boolean;

/**
 * Whether every member of `source` is assignable to `target`.
 */
export function isAssignable(
    checker: Checker,
    target: BindingType,
    source: BindingType,
    check: ConstituentCheck = constituentAssignable,
): boolean {
    const targets = constituents(checker, target);

    return constituents(checker, source).every((member) => check(checker, member, targets));
}

/**
 * Whether `type` is a Lit directive result, which is valid in any binding.
 */
export function isLitDirective(type: Type | HintType, checker?: Checker): boolean {
    if (isHintType(type)) return false;

    return isLit2Directive(type) || isLit1Directive(type, checker);
}

/**
 * Whether `type` is a Lit 2+ `DirectiveResult`.
 */
export function isLit2Directive(type: Type | HintType): boolean {
    if (isHintType(type)) return false;
    if (!(type.flags & TypeFlags.Object)) return false;

    return (
        type.getAliasSymbol()?.name === "DirectiveResult" ||
        type.getSymbol()?.name === "DirectiveResult" ||
        type.getProperty("_$litDirective$") !== undefined
    );
}

const PART_TYPE_NAMES: ReadonlySet<string> = new Set([
    "Part",
    "NodePart",
    "AttributePart",
    "BooleanAttributePart",
    "PropertyPart",
    "EventPart",
]);

/**
 * Whether `type` is a lit-html 1.x directive: `DirectiveFn` or `(part: Part) => void`.
 */
export function isLit1Directive(type: Type | HintType, checker?: Checker): boolean {
    if (isHintType(type)) return false;

    const alias = type.getAliasSymbol()?.name;

    if (alias === "DirectiveFn" || alias === "Directive") return true;
    if (!checker || !(type.flags & TypeFlags.Object)) return false;

    return type.getCallSignatures().some((signature) => {
        if (signature.parameters.length === 0) return false;
        if (!(checker.getReturnTypeOfSignature(signature).flags & TypeFlags.Void)) return false;

        const part = checker.getParameterType(signature, 0);
        const parts = part.isUnionType() ? part.getTypes() : [part];

        return parts.every((member) => PART_TYPE_NAMES.has(member.getSymbol()?.name ?? ""));
    });
}

const ANY_HINT: HintType = { kind: "any" };

/**
 * Whether some union member satisfies `test`, mirroring "can this binding ever
 * be X" checks. Anonymous object types without properties (function types,
 * index signatures) count as `any`, as they did in ts-simple-type; `any` only
 * matches when `matchAny` is set or `test` accepts it.
 */
export function someConstituent(
    checker: Checker,
    type: BindingType,
    test: (member: Type | HintType) => boolean,
    { matchAny = false }: { matchAny?: boolean } = {},
): boolean {
    return constituents(checker, type).some((member) => {
        if (isEmptyObject(member)) return matchAny || test(ANY_HINT);
        if (isLoose(member)) return matchAny || test(member);

        return test(member);
    });
}

function isEmptyObject(type: Type | HintType): boolean {
    if (isHintType(type)) return false;
    if (!(type.flags & TypeFlags.Object)) return false;
    if (type.isClassOrInterface() || type.isTypeReference()) return false;

    return type.getProperties().length === 0;
}

export function hasFlags(type: Type | HintType, flags: TypeFlags): boolean {
    return !isHintType(type) && (type.flags & flags) !== 0;
}

const PRIMITIVE_HINTS: ReadonlySet<HintType["kind"]> = new Set([
    "string",
    "number",
    "boolean",
    "bigint",
    "null",
    "undefined",
    "literal",
]);

export function isPrimitive(type: Type | HintType): boolean {
    if (isHintType(type)) return PRIMITIVE_HINTS.has(type.kind);

    return (type.flags & TypeFlags.Primitive) !== 0;
}

/**
 * Whether some member of `type` is primitive, as an attribute value must be.
 */
export function canBePrimitive(checker: Checker, type: BindingType): boolean {
    return someConstituent(checker, type, isPrimitive, { matchAny: true });
}

export function isNull(type: Type | HintType): boolean {
    return isHintType(type) ? type.kind === "null" : (type.flags & TypeFlags.Null) !== 0;
}

export function isUndefined(type: Type | HintType): boolean {
    return isHintType(type) ? type.kind === "undefined" : (type.flags & TypeFlags.Undefined) !== 0;
}

export function isAnyOrUnknown(type: Type | HintType): boolean {
    return isLoose(type);
}

/**
 * `type` without its `undefined` members.
 */
export function removeUndefined(checker: Checker, type: BindingType): BindingType {
    const members = constituents(checker, type);
    const kept = members.filter((member) => !isUndefined(member));

    if (kept.length === members.length) return type;
    if (kept.length === 1) return kept[0]!;

    return { kind: "union", types: kept };
}

/**
 * Whether a value of `type` can be passed to `addEventListener`: a function, or
 * an object with a callable `handleEvent`.
 */
export function isEventListenerType(checker: Checker, type: BindingType): boolean {
    return someConstituent(checker, type, (member) => isCallable(checker, member), {
        matchAny: true,
    });
}

function isCallable(checker: Checker, type: Type | HintType): boolean {
    if (isHintType(type)) return false;
    if (!(type.flags & (TypeFlags.Object | TypeFlags.Intersection))) return false;
    if (type.getCallSignatures().length > 0) return true;

    const handleEvent = type.getProperty("handleEvent");

    if (!handleEvent) return false;

    return isEventListenerType(checker, checker.getTypeOfSymbol(handleEvent));
}

const PRIMITIVE_ARRAY_HINTS = new WeakSet<HintType>();

/**
 * Marks a union of string literals as a whitespace separated list, like `role`.
 */
export function makePrimitiveArrayHint(union: HintType): HintType {
    PRIMITIVE_ARRAY_HINTS.add(union);

    return union;
}

export function isPrimitiveArrayHint(type: BindingType): type is HintType {
    return !isCheckerType(type) && PRIMITIVE_ARRAY_HINTS.has(type as HintType);
}

/**
 * Assignability for attribute bindings, where every value is stringified:
 * `max="123"` satisfies `number`, `""` satisfies `true`, `${bool}` becomes
 * `"true" | "false"` and objects become `"[object Object]"`.
 */
export const withStringCoercion: ConstituentCheck = (checker, source, targets) => {
    if (constituentAssignable(checker, source, targets)) return true;
    if (isHintType(source)) return false;
    if (isLitDirective(source, checker)) return true;

    const coerced = (literal: Type): boolean => constituentAssignable(checker, literal, targets);

    if (source.isStringLiteralType()) {
        const value = String(source.value);

        if (value === "" && coerced(checker.getTrueType())) return true;
        if (!Number.isNaN(Number(value))) {
            return coerced(checker.getNumberLiteralType(Number(value)));
        }

        return false;
    }

    if (source.flags & TypeFlags.Number) return coerced(checker.getStringType());

    if (source.isBooleanLiteralType())
        return coerced(checker.getStringLiteralType(String(source.value)));

    if (source.isNumberLiteralType())
        return coerced(checker.getStringLiteralType(String(source.value)));

    if (source.isObjectType() && source.getCallSignatures().length === 0) {
        return coerced(checker.getStringLiteralType("[object Object]"));
    }

    return false;
};

export function typeToString(checker: Checker, type: BindingType): string {
    if (isCheckerType(type)) return checker.typeToString(type);

    switch (type.kind) {
        case "literal":
            return typeof type.value === "string" ? JSON.stringify(type.value) : String(type.value);
        case "array":
            return `${typeToString(checker, type.element)}[]`;
        case "union":
            return type.types.map((member) => typeToString(checker, member)).join(" | ");
        default:
            return type.kind;
    }
}
