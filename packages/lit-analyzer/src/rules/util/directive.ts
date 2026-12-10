/**
 * @file Recognizes built-in and user-defined Lit directives in bindings.
 */

import type { RuleModuleContext } from "#rules/rule";
import type { HtmlNodeAttrAssignment } from "#types/html-node";
import { HtmlNodeAttrAssignmentKind } from "#types/html-node";
import { type BindingType, isLitDirective, removeUndefined } from "#typing/assignability";

import type { Expression } from "typescript/ast";
import { isCallExpression } from "typescript/ast/is";

export type BuiltInDirectiveKind =
    | "ifDefined"
    | "guard"
    | "classMap"
    | "styleMap"
    | "unsafeHTML"
    | "cache"
    | "repeat"
    | "live"
    | "templateContent"
    | "unsafeSVG"
    | "asyncReplace"
    | "asyncAppend";

export interface UserDefinedDirectiveKind {
    name: string;
}

export interface Directive {
    kind: BuiltInDirectiveKind | UserDefinedDirectiveKind;
    /**
     * The type the directive renders, when it differs from the expression type.
     */
    actualType?: () => BindingType | undefined;
    args: readonly Expression[];
}

const TEXT_ONLY_DIRECTIVES: ReadonlySet<string> = new Set([
    "unsafeHTML",
    "unsafeSVG",
    "cache",
    "repeat",
    "templateContent",
    "asyncReplace",
    "asyncAppend",
]);

function lazy<T>(read: () => T): () => T {
    let done = false;
    let value: T;

    return () => {
        if (!done) {
            value = read();
            done = true;
        }

        return value;
    };
}

const cache = new WeakMap<HtmlNodeAttrAssignment, Directive | null>();

export function getDirective(
    assignment: HtmlNodeAttrAssignment,
    context: RuleModuleContext,
): Directive | undefined {
    const cached = cache.get(assignment);

    if (cached !== undefined) return cached ?? undefined;

    const directive = readDirective(assignment, context);

    cache.set(assignment, directive ?? null);

    return directive;
}

function readDirective(
    assignment: HtmlNodeAttrAssignment,
    { checker }: RuleModuleContext,
): Directive | undefined {
    if (assignment.kind !== HtmlNodeAttrAssignmentKind.EXPRESSION) return undefined;

    const { expression } = assignment;

    if (!isCallExpression(expression)) return undefined;

    const functionName = expression.expression.getText();
    const args = Array.from(expression.arguments);
    const [first, second] = args;

    switch (functionName) {
        case "ifDefined":
            return {
                kind: "ifDefined",
                args,
                actualType: lazy(() =>
                    first ? removeUndefined(checker, checker.getTypeAtLocation(first)) : undefined,
                ),
            };

        case "live":
            return {
                kind: "live",
                args,
                actualType: lazy(() => (first ? checker.getTypeAtLocation(first) : undefined)),
            };

        case "guard":
            return {
                kind: "guard",
                args,
                actualType: lazy(() => {
                    if (!second) return undefined;

                    const [signature] = checker.getTypeAtLocation(second).getCallSignatures();

                    return signature ? checker.getReturnTypeOfSignature(signature) : undefined;
                }),
            };

        case "classMap":
        case "styleMap":
            return { kind: functionName, args, actualType: () => ({ kind: "string" }) };
    }

    if (TEXT_ONLY_DIRECTIVES.has(functionName)) {
        return { kind: functionName as BuiltInDirectiveKind, args };
    }

    const type = checker.getTypeAtLocation(expression);

    if (!isLitDirective(type, checker)) return undefined;

    // Generic `DirectiveFn<T>` factories declare what they render as `T`.
    const [typeArgument] =
        type.getAliasSymbol()?.name === "DirectiveFn" ? type.getAliasTypeArguments() : [];

    return {
        kind: { name: functionName },
        args,
        actualType: typeArgument ? () => typeArgument : undefined,
    };
}
