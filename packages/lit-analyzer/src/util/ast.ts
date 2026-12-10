/**
 * @file AST helpers.
 */

import type { Identifier, Node } from "typescript/ast";
import {
    isCallExpression,
    isClassDeclaration,
    isClassExpression,
    isFunctionDeclaration,
    isIdentifier,
    isInterfaceDeclaration,
    isMethodDeclaration,
    isPropertyDeclaration,
    isVariableDeclaration,
} from "typescript/ast/is";

export function findParent(
    node: Node | undefined,
    test: (node: Node) => boolean,
): Node | undefined {
    for (let current = node; current; current = current.parent) {
        if (test(current)) return current;
    }

    return undefined;
}

export function findChild(node: Node | undefined, test: (node: Node) => boolean): Node | undefined {
    if (!node) return undefined;
    if (test(node)) return node;

    return node.forEachChild((child) => findChild(child, test));
}

/**
 * The name of a declaration, or the callee identifier of a call.
 */
export function getNodeIdentifier(node: Node): Identifier | undefined {
    if (isIdentifier(node)) return node;
    if (isCallExpression(node)) return isIdentifier(node.expression) ? node.expression : undefined;

    if (
        isClassDeclaration(node) ||
        isClassExpression(node) ||
        isInterfaceDeclaration(node) ||
        isVariableDeclaration(node) ||
        isMethodDeclaration(node) ||
        isPropertyDeclaration(node) ||
        isFunctionDeclaration(node)
    ) {
        const { name } = node;

        return name && isIdentifier(name) ? name : undefined;
    }

    return undefined;
}
