/**
 * @file Inheritance through `extends`, `implements`, mixins and declaration-file types.
 */

import type { AnalyzerContext, InheritanceResult } from "#analyze/context";
import type {
    ComponentDeclarationKind,
    ComponentHeritageClause,
    ComponentHeritageClauseKind,
} from "#model";
import { findChild, findChildren, isClassLike, resolveDeclarationsDeep } from "#util/ast";

import { type HeritageClause, type Node, SyntaxKind } from "typescript/ast";
import {
    isCallExpression,
    isCallLikeExpression,
    isConstructSignatureDeclaration,
    isExpressionWithTypeArguments,
    isFunctionLike,
    isIdentifier,
    isInterfaceDeclaration,
    isIntersectionTypeNode,
    isObjectLiteralExpression,
    isParameterDeclaration,
    isReturnStatement,
    isTypeLiteralNode,
    isVariableDeclaration,
} from "typescript/ast/is";

interface InheritanceVisitor {
    context: AnalyzerContext;
    visitedNodes: Set<Node>;
    emitDeclaration(node: Node): void;
    emitDeclarationKind(kind: ComponentDeclarationKind): void;
    emitInheritance(kind: ComponentHeritageClauseKind, identifier: Node): void;
}

export function discoverInheritance(node: Node, context: AnalyzerContext): InheritanceResult {
    let declarationKind: ComponentDeclarationKind | undefined;
    const heritageClauses: ComponentHeritageClause[] = [];
    const declarationNodes = new Set<Node>();

    resolveStructure(node, {
        context,
        visitedNodes: new Set(),
        emitDeclaration: (declaration) => declarationNodes.add(declaration),
        emitDeclarationKind: (kind) => (declarationKind ??= kind),
        emitInheritance: (kind, identifier) =>
            heritageClauses.push({ kind, identifier, declaration: undefined }),
    });

    // Clauses are emitted innermost first.
    heritageClauses.reverse();

    return { declarationNodes: [...declarationNodes], heritageClauses, declarationKind };
}

function resolveStructure(node: Node, visitor: InheritanceVisitor): void {
    if (visitor.visitedNodes.has(node)) return;
    visitor.visitedNodes.add(node);

    if (isIdentifier(node)) {
        for (const declaration of resolveDeclarationsDeep(node, visitor.context)) {
            resolveStructure(declaration, visitor);
        }

        return;
    }

    if (isClassLike(node) || isInterfaceDeclaration(node)) {
        visitor.emitDeclarationKind(isClassLike(node) ? "class" : "interface");
        visitor.emitDeclaration(node);

        for (const heritage of node.heritageClauses ?? []) {
            for (const type of heritage.types) {
                const target = isExpressionWithTypeArguments(type)
                    ? type.expression
                    : type.typeName;

                resolveHeritage(heritage, target, visitor);
            }
        }

        return;
    }

    if (isTypeLiteralNode(node) || isObjectLiteralExpression(node)) {
        visitor.emitDeclarationKind("interface");
        visitor.emitDeclaration(node);

        return;
    }

    if (isFunctionLike(node) || isCallLikeExpression(node)) {
        visitor.emitDeclarationKind("mixin");

        if (isFunctionLike(node) && node.getSourceFile().isDeclarationFile) {
            findChildren(node.type, isIdentifier, (identifier) =>
                resolveStructure(identifier, visitor),
            );

            return;
        }

        // Prefer the first class in the body; otherwise follow a wrapping `return Mixin(...)`.
        const classDeclaration = findChild(node, isClassLike);

        if (classDeclaration) {
            resolveStructure(classDeclaration, visitor);

            return;
        }

        const returnStatement = findChild(node, isReturnStatement);
        const returned = returnStatement?.expression;

        // `return A(B(base))`: follow A, inherit from B and base.
        if (returned && returned !== node && isCallExpression(returned)) {
            for (const argument of returned.arguments)
                resolveHeritage(undefined, argument, visitor);

            resolveStructure(returned.expression, visitor);
        }

        return;
    }

    if (isVariableDeclaration(node)) {
        const target = node.initializer ?? node.type;

        if (target) resolveStructure(target, visitor);

        return;
    }

    if (isIntersectionTypeNode(node)) emitTypeLiteralDeclarations(node, visitor);
}

function resolveHeritage(
    heritage: HeritageClause | ComponentHeritageClauseKind | undefined,
    node: Node,
    visitor: InheritanceVisitor,
): void {
    // `extends MyMixin(Base1, Base2)`
    if (isCallExpression(node)) {
        for (const argument of node.arguments) resolveHeritage(heritage, argument, visitor);

        if (isIdentifier(node.expression)) resolveHeritage("mixin", node.expression, visitor);

        return;
    }

    if (!isIdentifier(node)) return;

    let emit = true;
    const declarations = resolveDeclarationsDeep(node, visitor.context);

    for (const declaration of declarations) {
        // `const Base = Mixin(base); class X extends Base {}`
        if (
            isVariableDeclaration(declaration) &&
            declaration.initializer &&
            isCallExpression(declaration.initializer)
        ) {
            let hasDeclaration = false;

            resolveStructure(declaration, {
                ...visitor,
                emitInheritance: () => {},
                emitDeclarationKind: () => {},
                emitDeclaration: () => {
                    hasDeclaration = true;
                },
            });

            if (!hasDeclaration) {
                resolveHeritage(heritage, declaration.initializer, visitor);
                emit = false;
            }
        } else if (isParameterDeclaration(declaration)) {
            // A parameter stands in for a base class that is already resolved.
            emit = false;
        }
    }

    if (!emit) return;

    const kind: ComponentHeritageClauseKind =
        typeof heritage === "string"
            ? heritage
            : heritage?.token === SyntaxKind.ImplementsKeyword ||
                (declarations.length > 0 && declarations.every(isInterfaceDeclaration))
              ? "implements"
              : "extends";

    visitor.emitInheritance(kind, node);
}

function emitTypeLiteralDeclarations(node: Node, visitor: InheritanceVisitor): void {
    if (!isTypeLiteralNode(node)) {
        node.forEachChild((child) => emitTypeLiteralDeclarations(child, visitor));

        return;
    }

    // `{ new (...args): T }` describes a mixin; follow the constructed type.
    const construct = node.members.find(isConstructSignatureDeclaration);

    if (construct?.type) {
        visitor.emitDeclarationKind("mixin");
        emitTypeLiteralDeclarations(construct.type, visitor);
    } else {
        visitor.emitDeclaration(node);
    }
}
