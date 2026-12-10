/**
 * @file AST and symbol helpers shared by the stages and flavors.
 */

import type { ModifierKind, VisibilityKind } from "#model";
import { recordNode, recordUnresolved } from "#util/dependencies";
import { resolveNodeValue } from "#util/resolve-node-value";
import { isNamePrivate } from "#util/text";

import {
    type ClassDeclaration,
    type ClassExpression,
    type Decorator,
    getLeadingCommentRanges,
    type Identifier,
    type InterfaceDeclaration,
    type NoSubstitutionTemplateLiteral,
    type Node,
    type StringLiteral,
    SyntaxKind,
} from "typescript/ast";
import {
    isClassDeclaration,
    isClassExpression,
    isDecorator,
    isFunctionDeclaration,
    isGetAccessorDeclaration,
    isIdentifier,
    isInterfaceDeclaration,
    isMethodDeclaration,
    isPropertyDeclaration,
    isPropertySignatureDeclaration,
    isTypeAliasDeclaration,
    isTypeLiteralNode,
    isTypeReferenceNode,
    isVariableDeclaration,
} from "typescript/ast/is";
import { type Checker, type Symbol, SymbolFlags } from "typescript/sync";

export interface CheckerContext {
    checker: Checker;
}

export function isClassLike(node: Node): node is ClassDeclaration | ClassExpression {
    return isClassDeclaration(node) || isClassExpression(node);
}

export function isStringLiteralLike(
    node: Node,
): node is StringLiteral | NoSubstitutionTemplateLiteral {
    return (
        node.kind === SyntaxKind.StringLiteral ||
        node.kind === SyntaxKind.NoSubstitutionTemplateLiteral
    );
}

/**
 * The symbol of a node, following aliases.
 */
export function getSymbol(node: Node, { checker }: CheckerContext): Symbol | undefined {
    let symbol = checker.getSymbolAtLocation(node);

    if (!symbol) {
        const identifier = getNodeIdentifier(node);

        symbol =
            identifier && identifier !== node ? checker.getSymbolAtLocation(identifier) : undefined;
    }

    // Each hop of an alias chain (imports, barrel re-exports) is a dependency.
    for (let hops = 0; symbol && symbol.flags & SymbolFlags.Alias && hops < 32; hops++) {
        for (const handle of symbol.declarations) recordNode(handle.resolve());

        symbol = checker.getImmediateAliasedSymbol(symbol);
    }

    if (!symbol || checker.isUnknownSymbol(symbol)) recordUnresolved();

    return symbol;
}

/**
 * Declarations of a symbol, with the value declaration first.
 */
export function resolveSymbolDeclarations(symbol: Symbol): Node[] {
    const valueDeclaration = symbol.valueDeclaration?.resolve();
    const declarations: Node[] = [];

    recordNode(valueDeclaration);

    for (const handle of symbol.declarations) {
        const node = handle.resolve();

        recordNode(node);

        if (node && node !== valueDeclaration) declarations.push(node);
    }

    return valueDeclaration ? [valueDeclaration, ...declarations] : declarations;
}

export function resolveDeclarations(node: Node, context: CheckerContext): Node[] {
    const symbol = getSymbol(node, context);

    return symbol ? resolveSymbolDeclarations(symbol) : [];
}

/**
 * Declarations of a node, following `const A = B` and `type A = B` chains.
 */
export function resolveDeclarationsDeep(
    node: Node,
    context: CheckerContext,
    seen = new Set<Node>(),
): Node[] {
    const declarations: Node[] = [];

    for (const declaration of resolveDeclarations(node, context)) {
        if (seen.has(declaration)) continue;
        seen.add(declaration);

        if (
            isVariableDeclaration(declaration) &&
            declaration.initializer &&
            isIdentifier(declaration.initializer)
        ) {
            declarations.push(...resolveDeclarationsDeep(declaration.initializer, context, seen));
        } else if (isTypeAliasDeclaration(declaration) && isIdentifier(declaration.type)) {
            declarations.push(...resolveDeclarationsDeep(declaration.type, context, seen));
        } else {
            declarations.push(declaration);
        }
    }

    return declarations;
}

export function hasModifier(node: Node, kind: SyntaxKind): boolean {
    return node.getModifiers()?.some((modifier) => modifier.kind === kind) ?? false;
}

export function getModifiersFromNode(node: Node): Set<ModifierKind> | undefined {
    const modifiers = new Set<ModifierKind>();

    if (hasModifier(node, SyntaxKind.ReadonlyKeyword) || isGetAccessorDeclaration(node)) {
        modifiers.add("readonly");
    }

    if (hasModifier(node, SyntaxKind.StaticKeyword)) modifiers.add("static");

    return modifiers.size ? modifiers : undefined;
}

export function getMemberVisibilityFromNode(node: Node): VisibilityKind | undefined {
    const name = (node as { name?: Node }).name;

    if (
        hasModifier(node, SyntaxKind.PrivateKeyword) ||
        (name && isIdentifier(name) && isNamePrivate(name.text)) ||
        name?.kind === SyntaxKind.PrivateIdentifier
    ) {
        return "private";
    }

    if (hasModifier(node, SyntaxKind.ProtectedKeyword)) return "protected";

    // Only TypeScript sources are public by default.
    return getNodeSourceFileLang(node) === "ts" ? "public" : undefined;
}

export function getDecorators(node: Node): readonly Decorator[] {
    const modifiers = (node as { modifiers?: readonly Node[] }).modifiers;

    return modifiers?.filter(isDecorator) ?? [];
}

export interface InterfaceKey {
    key: string;
    keyNode: Node;
    identifier?: Node;
    declaration?: Node;
}

/**
 * Keys of an interface like `HTMLElementTagNameMap` and the types they map to.
 */
export function getInterfaceKeys(
    declaration: InterfaceDeclaration,
    context: CheckerContext,
): InterfaceKey[] {
    const keys: InterfaceKey[] = [];

    for (const member of declaration.members) {
        if (!isPropertySignatureDeclaration(member) || !member.type) continue;

        const resolved = resolveNodeValue(member.name, context);

        if (!resolved) continue;

        if (isTypeReferenceNode(member.type)) {
            keys.push({
                key: String(resolved.value),
                keyNode: resolved.node,
                identifier: member.type.typeName,
            });
        } else if (isTypeLiteralNode(member.type)) {
            keys.push({
                key: String(resolved.value),
                keyNode: resolved.node,
                declaration: member.type,
            });
        }
    }

    return keys;
}

export function findChild<T extends Node>(
    node: Node | undefined,
    test: (node: Node) => node is T,
): T | undefined {
    if (!node) return undefined;
    if (test(node)) return node;

    return node.forEachChild((child) => findChild(child, test));
}

export function findChildren<T extends Node>(
    node: Node | undefined,
    test: (node: Node) => node is T,
    emit: (node: T) => void,
): void {
    if (!node) return;
    if (test(node)) emit(node);

    node.forEachChild((child) => findChildren(child, test, emit));
}

export function getNodeSourceFileLang(node: Node): "js" | "ts" {
    return node.getSourceFile().fileName.endsWith("ts") ? "ts" : "js";
}

export function getLeadingCommentForNode(node: Node): string | undefined {
    const text = node.getSourceFile().text;
    const [range] = getLeadingCommentRanges(text, node.pos) ?? [];

    return range ? text.slice(range.pos, range.end) : undefined;
}

export function getNodeIdentifier(node: Node): Identifier | undefined {
    if (isIdentifier(node)) return node;

    if (
        isClassLike(node) ||
        isInterfaceDeclaration(node) ||
        isVariableDeclaration(node) ||
        isMethodDeclaration(node) ||
        isPropertyDeclaration(node) ||
        isFunctionDeclaration(node)
    ) {
        const name = node.name as Node | undefined;

        return name && isIdentifier(name) ? name : undefined;
    }

    return undefined;
}

export function getNodeName(node: Node): string | undefined {
    return getNodeIdentifier(node)?.text;
}
