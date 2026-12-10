/**
 * @file Shared assertions for analyzer tests.
 */

import {
    type ComponentMember,
    type ComponentMemberProperty,
    type HintType,
    isHintType,
    type MemberType,
} from "#index";

import { type Checker, type Type, TypeFlags } from "typescript/sync";
import { expect } from "vitest";

export type ExpectedMember = Partial<Omit<ComponentMember, "type">> & { type?: () => HintType };

/**
 * Whether `actual` is assignable to the expected hint. `object` means `{}`: anything but null and
 * undefined.
 */
export function isAssignableToHint(
    checker: Checker,
    actual: MemberType,
    expected: HintType,
): boolean {
    if (expected.kind === "any" || expected.kind === "unknown") return true;

    if (expected.kind === "union") {
        if (isHintType(actual) && actual.kind === "union") {
            return actual.types.every((member) => isAssignableToHint(checker, member, expected));
        }

        return expected.types.some((member) => isAssignableToHint(checker, actual, member));
    }

    if (isHintType(actual)) return isHintAssignable(actual, expected);

    return isTypeAssignableToHint(checker, actual, expected);
}

function isHintAssignable(actual: HintType, expected: HintType): boolean {
    switch (actual.kind) {
        case "any":
            return true;
        case "union":
            return actual.types.every((member) => isHintAssignable(member, expected));
        case "literal":
            return expected.kind === "literal"
                ? expected.value === actual.value
                : expected.kind === typeof actual.value || expected.kind === "object";
        case "array":
            return (
                expected.kind === "object" ||
                (expected.kind === "array" && isHintAssignable(actual.element, expected.element))
            );
        case "null":
        case "undefined":
            return expected.kind === actual.kind;
        default:
            return expected.kind === actual.kind || expected.kind === "object";
    }
}

function isTypeAssignableToHint(checker: Checker, actual: Type, expected: HintType): boolean {
    if (actual.flags & TypeFlags.Any) return true;

    const target = ((): Type | undefined => {
        switch (expected.kind) {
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
                return typeof expected.value === "string"
                    ? checker.getStringLiteralType(expected.value)
                    : typeof expected.value === "number"
                      ? checker.getNumberLiteralType(expected.value)
                      : expected.value
                        ? checker.getTrueType()
                        : checker.getFalseType();
            default:
                return undefined;
        }
    })();

    if (target) return checker.isTypeAssignableTo(actual, target);

    if (expected.kind === "object")
        return !(actual.flags & (TypeFlags.Null | TypeFlags.Undefined | TypeFlags.Void));

    if (expected.kind === "array") return checker.isArrayType(actual);

    return false;
}

export function describeType(checker: Checker, type: MemberType): string {
    return isHintType(type) ? JSON.stringify(type) : checker.typeToString(type);
}

/**
 * Assert that `actual` holds exactly the expected members, comparing only the keys each expectation
 * sets.
 */
export function assertHasMembers(
    actual: readonly ComponentMember[],
    expected: readonly ExpectedMember[],
    checker?: Checker,
): void {
    expect(actual).toHaveLength(expected.length);

    for (const expectedMember of expected) {
        const matches = actual.filter(
            (member) =>
                member.kind === expectedMember.kind &&
                member.attrName === expectedMember.attrName &&
                member.propName === expectedMember.propName,
        );
        const name = expectedMember.propName ?? expectedMember.attrName;

        expect(matches, `member ${expectedMember.kind} ${name}`).toHaveLength(1);

        const member = matches[0]!;

        for (const key of [
            "default",
            "visibility",
            "reflect",
            "required",
            "deprecated",
            "typeHint",
        ] as const) {
            if (key in expectedMember)
                expect(member[key], `${key} of ${name}`).toEqual(expectedMember[key]);
        }

        if ("jsDoc" in expectedMember) {
            expect(member.jsDoc?.description, `jsDoc of ${name}`).toBe(
                expectedMember.jsDoc?.description,
            );
        }

        if ("meta" in expectedMember) {
            const { node: _node, ...meta } = member.meta ?? {};

            expect(meta, `meta of ${name}`).toEqual(expectedMember.meta);
        }

        if ("type" in expectedMember) {
            expect(typeof member.type, `type of ${name}`).toBe(typeof expectedMember.type);

            if (expectedMember.type && member.type) {
                if (!checker) throw new Error("A checker is required to compare types");

                const actualType = member.type();
                const expectedType = expectedMember.type();

                expect(
                    isAssignableToHint(checker, actualType, expectedType),
                    `type of ${name}: ${describeType(checker, actualType)} is not ${JSON.stringify(expectedType)}`,
                ).toBe(true);
            }
        }
    }
}

export function getComponentProp(
    members: readonly ComponentMember[],
    propName: string,
): ComponentMemberProperty | undefined {
    return members.find(
        (member): member is ComponentMemberProperty =>
            member.kind === "property" && member.propName === propName,
    );
}

export function getAttributeNames(members: readonly ComponentMember[]): string[] {
    return members.flatMap((member) => (member.attrName === undefined ? [] : [member.attrName]));
}

export function getPropertyNames(members: readonly ComponentMember[]): string[] {
    return members.flatMap((member) => (member.kind === "property" ? [member.propName] : []));
}
