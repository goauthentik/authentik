/**
 * @file Assignability checks per binding kind, reporting through the rule context.
 */

import type { RuleModuleContext } from "#rules/rule";
import type { BindingTypes } from "#rules/util/binding-types";
import {
    type HtmlNodeAttr,
    type HtmlNodeAttrAssignment,
    HtmlNodeAttrAssignmentKind,
} from "#types/html-node";
import {
    type BindingType,
    constituents,
    isAssignable,
    isCheckerType,
    isLit1Directive,
    isLit2Directive,
    isLitDirective,
    isPrimitiveArrayHint,
    typeToString,
    withStringCoercion,
} from "#typing/assignability";
import { documentRangeToSFRange, rangeFromHtmlNodeAttr } from "#util/range";

import type { HintType } from "@goauthentik/web-component-analyzer";

import { TypeFlags, type Type } from "typescript/sync";

const BOOLEAN_OR_NULLISH: HintType = {
    kind: "union",
    types: [{ kind: "boolean" }, { kind: "undefined" }, { kind: "null" }],
};

const BOOLEAN: HintType = { kind: "boolean" };

function notAssignableMessage(context: RuleModuleContext, { typeA, typeB }: BindingTypes): string {
    return `Type '${typeToString(context.checker, typeB)}' is not assignable to '${typeToString(context.checker, typeA)}'`;
}

export function isAssignableInBooleanBinding(
    htmlAttr: HtmlNodeAttr,
    { typeA, typeB }: BindingTypes,
    context: RuleModuleContext,
): boolean {
    const { checker } = context;

    if (!isAssignable(checker, BOOLEAN_OR_NULLISH, typeB)) {
        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Type '${typeToString(checker, typeB)}' is not assignable to 'boolean'`,
        });

        return false;
    }

    if (!isAssignable(checker, typeA, BOOLEAN)) {
        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `You are using a boolean binding on a non boolean type '${typeToString(checker, typeA)}'`,
            fix: () => {
                const newModifier = context.htmlStore.getHtmlAttrTarget(htmlAttr) ? "" : ".";

                return {
                    message: newModifier
                        ? `Use '${newModifier}' modifier instead`
                        : `Remove '${htmlAttr.modifier ?? ""}' modifier`,
                    actions: [{ kind: "changeAttributeModifier", htmlAttr, newModifier }],
                };
            },
        });

        return false;
    }

    return true;
}

export function isAssignableInPropertyBinding(
    htmlAttr: HtmlNodeAttr,
    types: BindingTypes,
    context: RuleModuleContext,
): boolean {
    const security = isAssignableBindingUnderSecuritySystem(htmlAttr, types, context);

    if (security !== undefined) return security;

    if (!isAssignable(context.checker, types.typeA, types.typeB)) {
        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: notAssignableMessage(context, types),
        });

        return false;
    }

    return true;
}

/**
 * Element bindings (`<div ${x}>`) only accept Lit 2 directives.
 */
export function isAssignableInElementBinding(
    htmlAttr: HtmlNodeAttr,
    type: BindingType,
    context: RuleModuleContext,
): boolean {
    const members = constituents(context.checker, type);

    const isAny = (member: Type | HintType) =>
        isCheckerType(member) ? (member.flags & TypeFlags.Any) !== 0 : member.kind === "any";

    if (members.some(isAny) || members.every((member) => isLit2Directive(member))) {
        return true;
    }

    const lit1 = members.some((member) => isLit1Directive(member, context.checker));
    const text = typeToString(context.checker, type);

    context.report({
        location: rangeFromHtmlNodeAttr(htmlAttr),
        message: lit1
            ? `Type '${text}' is a lit-html 1.0 directive, not a Lit 2 directive'`
            : `Type '${text}' is not a Lit 2 directive'`,
    });

    return false;
}

export function isAssignableInAttributeBinding(
    htmlAttr: HtmlNodeAttr,
    types: BindingTypes,
    context: RuleModuleContext,
): boolean | undefined {
    const { assignment } = htmlAttr;

    if (!assignment) return undefined;

    if (assignment.kind === HtmlNodeAttrAssignmentKind.BOOLEAN) {
        if (!isAssignable(context.checker, types.typeA, types.typeB)) {
            context.report({
                location: rangeFromHtmlNodeAttr(htmlAttr),
                message: notAssignableMessage(context, types),
            });

            return false;
        }

        return true;
    }

    // Static strings are written by the developer, so they skip security checks.
    if (assignment.kind !== HtmlNodeAttrAssignmentKind.STRING) {
        const security = isAssignableBindingUnderSecuritySystem(htmlAttr, types, context);

        if (security !== undefined) return security;
    }

    const primitiveArray = isAssignableInPrimitiveArray(assignment, types, context);

    if (primitiveArray !== undefined) return primitiveArray;

    if (!isAssignable(context.checker, types.typeA, types.typeB, withStringCoercion)) {
        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: notAssignableMessage(context, types),
        });

        return false;
    }

    return true;
}

/**
 * Checks each item of a whitespace separated value, like `role="button listitem"`.
 */
export function isAssignableInPrimitiveArray(
    assignment: HtmlNodeAttrAssignment,
    { typeA, typeB }: BindingTypes,
    context: RuleModuleContext,
): boolean | undefined {
    if (
        assignment.kind !== HtmlNodeAttrAssignmentKind.STRING &&
        assignment.kind !== HtmlNodeAttrAssignmentKind.EXPRESSION
    ) {
        return undefined;
    }

    if (!isPrimitiveArrayHint(typeA) || !isCheckerType(typeB) || !typeB.isStringLiteralType()) {
        return undefined;
    }

    const { checker } = context;
    const parts = String(typeB.value).split(/(\s+)/g);
    const invalid: string[] = [];
    let offset = 0;

    for (const value of parts) {
        if (value !== "" && !/\s+/.test(value)) {
            const literal = checker.getStringLiteralType(value);

            if (!isAssignable(checker, typeA, literal, withStringCoercion)) {
                invalid.push(value);

                if (assignment.kind === HtmlNodeAttrAssignmentKind.STRING) {
                    const start = assignment.location.start + offset;

                    context.report({
                        location: documentRangeToSFRange(assignment.htmlAttr.document, {
                            start,
                            end: start + value.length,
                        }),
                        message: `The value '${value}' is not assignable to '${typeToString(checker, typeA)}'`,
                    });
                }
            }
        }

        offset += value.length;
    }

    if (assignment.kind === HtmlNodeAttrAssignmentKind.EXPRESSION && invalid.length > 0) {
        const multiple = invalid.length > 1;

        context.report({
            location: rangeFromHtmlNodeAttr(assignment.htmlAttr),
            message: `The value${multiple ? "s" : ""} ${invalid.map((v) => `'${v}'`).join(", ")} ${multiple ? "are" : "is"} not assignable to '${typeToString(checker, typeA)}'`,
        });
    }

    return invalid.length === 0;
}

/**
 * Attribute names mapped to the nominal types the Closure security policy accepts.
 */
type SecurityOverrideMap = Record<string, readonly string[] | undefined>;

const CLOSURE_SCOPED_OVERRIDES: Record<string, SecurityOverrideMap | undefined> = {
    iframe: { src: ["TrustedResourceUrl"] },
    a: { href: ["TrustedResourceUrl", "SafeUrl", "string"] },
    img: { src: ["TrustedResourceUrl", "SafeUrl", "string"] },
    script: { src: ["TrustedResourceUrl"] },
    source: { src: ["TrustedResourceUrl", "SafeUrl"] },
};

const CLOSURE_GLOBAL_OVERRIDES: SecurityOverrideMap = {
    style: ["SafeStyle", "string"],
};

/**
 * Returns a verdict when the security system governs this binding, else `undefined`.
 */
export function isAssignableBindingUnderSecuritySystem(
    htmlAttr: HtmlNodeAttr,
    { typeB }: BindingTypes,
    context: RuleModuleContext,
): boolean | undefined {
    if (context.config.securitySystem !== "ClosureSafeTypes") return undefined;

    const allowed =
        CLOSURE_SCOPED_OVERRIDES[htmlAttr.htmlNode.tagName]?.[htmlAttr.name] ??
        CLOSURE_GLOBAL_OVERRIDES[htmlAttr.name];

    if (!allowed) return undefined;

    const { checker } = context;
    const members = constituents(checker, typeB);

    // `any` binds anywhere and directives handle their own security.
    if (members.some((member) => !isCheckerType(member) && member.kind === "any")) return undefined;
    if (members.some((member) => isCheckerType(member) && member.flags & TypeFlags.Any)) {
        return undefined;
    }
    if (members.some((member) => isLitDirective(member, checker))) return undefined;

    if (!members.every((member) => matchesNominalType(allowed, member))) {
        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Type '${typeToString(checker, typeB)}' is not assignable to '${allowed.join(" | ")}'. This is due to Closure Safe Type enforcement.`,
        });

        return false;
    }

    return true;
}

/**
 * Extracts `SafeUrl` from a Clutz name like `module$contents$goog$html$SafeUrl_SafeUrl`.
 */
function normalizeTypeName(typeName: string): string | undefined {
    return /module\$.*_(.*)/.exec(typeName)?.[1];
}

function matchesNominalType(allowed: readonly string[], type: BindingType): boolean {
    if (!isCheckerType(type)) {
        return (
            allowed.includes("string") &&
            (type.kind === "string" || (type.kind === "literal" && typeof type.value === "string"))
        );
    }

    const name = type.getSymbol()?.name ?? type.getAliasSymbol()?.name;

    if (name !== undefined) {
        if (allowed.includes(name)) return true;

        const normalized = normalizeTypeName(name);

        if (normalized !== undefined && allowed.includes(normalized)) return true;
    }

    return (type.flags & TypeFlags.StringLike) !== 0 && allowed.includes("string");
}
