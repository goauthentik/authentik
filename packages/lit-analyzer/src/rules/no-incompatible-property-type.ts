/**
 * @file Validates a Lit `@property` `type` option against the declared property type.
 */

import type { RuleModule, RuleModuleContext } from "#rules/rule";
import { isCheckerType, someConstituent, typeToString } from "#typing/assignability";
import { rangeFromNode } from "#util/range";

import type {
    HintType,
    LitElementPropertyConfig,
    MemberType,
} from "@goauthentik/web-component-analyzer";

import type { Node } from "typescript/ast";
import { TypeFlags, type Type } from "typescript/sync";

/**
 * The type kinds Lit's default converter understands.
 */
type ConverterKind = "string" | "number" | "boolean" | "array" | "object";

const CONVERTER_KINDS: readonly ConverterKind[] = [
    "string",
    "number",
    "boolean",
    "array",
    "object",
];

const LIT_TYPE_NAMES: Record<ConverterKind, string> = {
    string: "String",
    number: "Number",
    boolean: "Boolean",
    array: "Array",
    object: "Object",
};

function joinOr(items: readonly string[]): string {
    if (items.length <= 1) return items.join("");

    return `${items.slice(0, -1).join(", ")} or ${items.at(-1)}`;
}

function memberMatches(
    context: RuleModuleContext,
    member: Type | HintType,
    kind: ConverterKind | "any",
): boolean {
    if (!isCheckerType(member)) {
        if (member.kind === "literal") return typeof member.value === kind;

        return member.kind === kind;
    }

    const { flags } = member;

    switch (kind) {
        case "string":
            return (flags & TypeFlags.StringLike) !== 0;
        case "number":
            return (flags & TypeFlags.NumberLike) !== 0;
        case "boolean":
            return (flags & TypeFlags.BooleanLike) !== 0;
        case "any":
            return (flags & TypeFlags.Any) !== 0;
        case "array":
            return context.checker.isArrayType(member) || context.checker.isTupleType(member);
        case "object":
            return (
                (flags & TypeFlags.Object) !== 0 &&
                member.getCallSignatures().length === 0 &&
                !context.checker.isArrayType(member) &&
                !context.checker.isTupleType(member)
            );
    }
}

/**
 * Memoized "can the property hold a value of this kind" tests.
 */
function prepareTester(context: RuleModuleContext, type: MemberType) {
    const results = new Map<ConverterKind | "any", boolean>();
    const isAssignableTo = (kind: ConverterKind | "any"): boolean => {
        let result = results.get(kind);

        if (result === undefined) {
            result =
                kind === "any"
                    ? someConstituent(context.checker, type, (m) =>
                          memberMatches(context, m, "any"),
                      )
                    : someConstituent(context.checker, type, (m) =>
                          memberMatches(context, m, kind),
                      );
            results.set(kind, result);
        }

        return result;
    };

    let accepted: ConverterKind[] | undefined;
    const acceptedKinds = () => (accepted ??= CONVERTER_KINDS.filter(isAssignableTo));

    return { isAssignableTo, acceptedKinds };
}

function validateLitPropertyConfig(
    node: Node,
    config: LitElementPropertyConfig,
    propName: string,
    propType: MemberType,
    context: RuleModuleContext,
): void {
    const { checker } = context;

    if (typeof config.type === "string" && !config.hasConverter) {
        context.report({
            location: rangeFromNode(node),
            message: `'${config.type}' is not a valid type for the default converter.`,
            fixMessage:
                config.attribute !== false
                    ? "Have you considered '{attribute: false}' instead?"
                    : "Have you considered removing 'type'?",
        });
    }

    // A custom converter decides the conversion itself.
    if (config.hasConverter || typeof config.type === "string") return;

    const { isAssignableTo, acceptedKinds } = prepareTester(context, propType);

    if (config.type) {
        const declared = config.type.kind as ConverterKind;

        if (!CONVERTER_KINDS.includes(declared)) return;
        if (isAssignableTo(declared) || isAssignableTo("any")) return;

        if (acceptedKinds().length > 0) {
            context.report({
                location: rangeFromNode(node),
                message: `@property type should be ${joinOr(acceptedKinds().map((kind) => `'${LIT_TYPE_NAMES[kind]}'`))} instead of '${LIT_TYPE_NAMES[declared]}'`,
            });
        } else if (declared !== "object") {
            // `Object` is an escape hatch.
            context.report({
                location: rangeFromNode(node),
                message: `@property type '${typeToString(checker, config.type)}' is not assignable to the actual type '${typeToString(checker, propType)}'`,
            });
        }

        return;
    }

    if (config.attribute === false) return;

    // String conversion is the default.
    if (isAssignableTo("any") || isAssignableTo("string")) return;

    if (acceptedKinds().length > 0) {
        const options = [
            ...acceptedKinds().map((kind) => `'{type: ${LIT_TYPE_NAMES[kind]}}'`),
            ...(isAssignableTo("array") || isAssignableTo("object")
                ? ["'{attribute: false}'"]
                : []),
        ];

        context.report({
            location: rangeFromNode(node),
            message: `Missing ${joinOr(options)} on @property decorator for '${propName}'`,
        });
    } else {
        context.report({
            location: rangeFromNode(node),
            message: `The built in converter doesn't handle the property type '${typeToString(checker, propType)}'.`,
            fixMessage: `Please add '{attribute: false}' on @property decorator for '${propName}'`,
        });
    }
}

const rule: RuleModule = {
    id: "no-incompatible-property-type",
    meta: { priority: "low" },
    visitComponentMember(member, context) {
        if (member.kind !== "property" || member.modifiers?.has("static") || !member.meta) return;

        const node = member.meta.node?.type ?? member.node;

        if (node.getSourceFile().fileName !== context.file.fileName) return;

        validateLitPropertyConfig(
            member.meta.node?.type ?? member.meta.node?.decorator?.expression ?? member.node,
            member.meta,
            member.propName,
            member.type?.() ?? { kind: "any" },
            context,
        );
    },
};

export default rule;
