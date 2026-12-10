/**
 * @file Constant folding for the small set of expressions component metadata uses.
 */

import { isStringLiteralLike, resolveDeclarations } from "#util/ast";

import { type Node, SyntaxKind } from "typescript/ast";
import {
    isArrayLiteralExpression,
    isAsExpression,
    isComputedPropertyName,
    isEnumMember,
    isFunctionDeclaration,
    isGetAccessorDeclaration,
    isIdentifier,
    isLiteralTypeNode,
    isMethodDeclaration,
    isNumericLiteral,
    isObjectLiteralExpression,
    isParenthesizedExpression,
    isPrefixUnaryExpression,
    isPropertyAccessExpression,
    isPropertyAssignment,
    isReturnStatement,
    isTypeAliasDeclaration,
    isTypeAssertion,
    isTypeReferenceNode,
    isVariableDeclaration,
} from "typescript/ast/is";
import type { Checker } from "typescript/sync";

export interface ResolveNodeValueContext {
    checker?: Checker;
    /**
     * Return `undefined` for identifiers that cannot be resolved instead of their text.
     */
    strict?: boolean;
    depth?: number;
}

export interface ResolvedNodeValue {
    value: unknown;
    node: Node;
}

const MAX_DEPTH = 10;

/**
 * Resolve a constant value from a node, or `undefined` if it has none.
 */
export function resolveNodeValue(
    node: Node | undefined,
    context: ResolveNodeValueContext,
): ResolvedNodeValue | undefined {
    if (!node) return undefined;

    const depth = (context.depth ?? 0) + 1;

    if (depth > MAX_DEPTH) return undefined;

    const next = { ...context, depth };
    const resolve = (child: Node | undefined) => resolveNodeValue(child, next);

    if (isStringLiteralLike(node)) return { value: node.text, node };
    if (isNumericLiteral(node)) return { value: Number(node.text), node };

    switch (node.kind) {
        case SyntaxKind.TrueKeyword:
            return { value: true, node };
        case SyntaxKind.FalseKeyword:
            return { value: false, node };
        case SyntaxKind.NullKeyword:
            return { value: null, node };
        case SyntaxKind.UndefinedKeyword:
            return { value: undefined, node };
    }

    if (isPrefixUnaryExpression(node)) {
        return {
            value: applyPrefixUnaryOperator(resolve(node.operand)?.value, node.operator),
            node,
        };
    }

    if (isObjectLiteralExpression(node)) {
        const object: Record<string, unknown> = {};

        for (const property of node.properties) {
            if (!isPropertyAssignment(property)) continue;

            const name = resolve(property.name)?.value || property.name.getText();
            const resolved = resolve(property.initializer);

            if (resolved && typeof name === "string") object[name] = resolved.value;
        }

        return { value: object, node };
    }

    if (isArrayLiteralExpression(node)) {
        return { value: node.elements.map((element) => resolve(element)?.value), node };
    }

    if (isVariableDeclaration(node)) return resolve(node.initializer);

    // `MyEnum.RED`
    if (isPropertyAccessExpression(node)) return resolve(node.name);

    // `{ [expression]: "value" }`
    if (isComputedPropertyName(node)) return resolve(node.expression);

    if (isEnumMember(node)) {
        if (node.initializer) return resolve(node.initializer);

        const enumName = (node.parent as Node & { name: Node }).name.getText();

        return { value: `${enumName}.${node.name.getText()}`, node };
    }

    if (isIdentifier(node) && context.checker) {
        const [declaration] = resolveDeclarations(node, { checker: context.checker });

        if (declaration) {
            const resolved = resolve(declaration);

            if (context.strict || resolved) return resolved;
        }

        return context.strict ? undefined : { value: node.text, node };
    }

    if (isAsExpression(node) || isTypeAssertion(node) || isParenthesizedExpression(node)) {
        return resolve(node.expression);
    }

    // `static get is() { return "my-element"; }`
    if (
        (isGetAccessorDeclaration(node) ||
            isMethodDeclaration(node) ||
            isFunctionDeclaration(node)) &&
        node.body
    ) {
        const statement = node.body.statements.find(isReturnStatement);

        return statement ? resolve(statement.expression) : undefined;
    }

    if (isTypeAliasDeclaration(node)) return resolve(node.type);
    if (isLiteralTypeNode(node)) return resolve(node.literal);
    if (isTypeReferenceNode(node)) return resolve(node.typeName);

    return undefined;
}

function applyPrefixUnaryOperator(value: unknown, operator: SyntaxKind): unknown {
    if (typeof value === "object" && value !== null) return value;

    switch (operator) {
        case SyntaxKind.MinusToken:
            return -(value as number);
        case SyntaxKind.PlusToken:
            return +(value as number);
        case SyntaxKind.ExclamationToken:
            return !value;
    }

    return value;
}
