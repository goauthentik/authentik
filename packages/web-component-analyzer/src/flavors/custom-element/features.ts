/**
 * @file Members, methods and events of vanilla custom elements.
 */

import type { DeclarationContext } from "#analyze/context";
import type { ComponentEvent, ComponentMember, ComponentMethod } from "#model";
import {
    getMemberVisibilityFromNode,
    getModifiersFromNode,
    hasModifier,
    isStringLiteralLike,
} from "#util/ast";
import { lazyChecked } from "#util/checker";
import { getJsDoc } from "#util/js-doc";
import { resolveNodeValue } from "#util/resolve-node-value";
import { isNamePrivate } from "#util/text";
import { relaxType } from "#util/type";

import { type Node, SyntaxKind } from "typescript/ast";
import {
    isArrayLiteralExpression,
    isBinaryExpression,
    isCallLikeExpression,
    isConstructorDeclaration,
    isExpressionStatement,
    isGetAccessorDeclaration,
    isIdentifier,
    isMethodDeclaration,
    isMethodSignatureDeclaration,
    isNewExpression,
    isPropertyAccessExpression,
    isPropertyDeclaration,
    isPropertySignatureDeclaration,
    isReturnStatement,
    isSetAccessorDeclaration,
} from "typescript/ast/is";

export function discoverMembers(
    node: Node,
    context: DeclarationContext,
): ComponentMember[] | undefined {
    const { checker } = context;

    // Only members declared directly on the declaration being visited.
    if (node.parent !== context.declarationNode) return undefined;

    // `static get observedAttributes() { return ["a", "b"]; }`
    if (isGetAccessorDeclaration(node) && hasModifier(node, SyntaxKind.StaticKeyword)) {
        if (node.name.getText() !== "observedAttributes" || !node.body) return undefined;

        const statements = node.body.statements;
        const returned =
            statements.find(isReturnStatement)?.expression ??
            statements.find(isArrayLiteralExpression);

        if (!returned || !isArrayLiteralExpression(returned)) return [];

        return returned.elements.filter(isStringLiteralLike).map((element): ComponentMember => ({
            priority: "medium",
            node: element,
            jsDoc: getJsDoc(element),
            kind: "attribute",
            attrName: element.text,
            type: undefined,
        }));
    }

    // `class { myProp = "hello"; }`
    if (isPropertyDeclaration(node) || isPropertySignatureDeclaration(node)) {
        const name = node.name;

        if (!isIdentifier(name) && !isStringLiteralLike(name)) return undefined;
        if (name.text === "prototype") return undefined;

        const initializer = isPropertyDeclaration(node) ? node.initializer : undefined;
        const resolved = initializer ? resolveNodeValue(initializer, context) : undefined;

        return [
            {
                priority: "high",
                node,
                kind: "property",
                jsDoc: getJsDoc(node),
                propName: name.text,
                type: lazyChecked(checker, () => checker.getTypeAtLocation(node)),
                default: resolved ? resolved.value : initializer?.getText(),
                visibility: getMemberVisibilityFromNode(node),
                modifiers: getModifiersFromNode(node),
            },
        ];
    }

    // `class { set myProp(value: string) {} }`
    if (isSetAccessorDeclaration(node) || isGetAccessorDeclaration(node)) {
        if (!isIdentifier(node.name)) return undefined;

        const parameter = isSetAccessorDeclaration(node) ? node.parameters[0] : undefined;

        return [
            {
                priority: "high",
                node,
                jsDoc: getJsDoc(node),
                kind: "property",
                propName: node.name.text,
                type: lazyChecked(checker, () => checker.getTypeAtLocation(parameter ?? node)),
                visibility: getMemberVisibilityFromNode(node),
                modifiers: getModifiersFromNode(node),
            },
        ];
    }

    // `constructor() { super(); this.title = "Hello"; }`
    if (isConstructorDeclaration(node) && node.body) {
        const members: ComponentMember[] = [];

        for (const statement of node.body.statements) {
            if (!isExpressionStatement(statement) || !isBinaryExpression(statement.expression))
                continue;

            const { left, right } = statement.expression;

            if (
                !isPropertyAccessExpression(left) ||
                left.expression.kind !== SyntaxKind.ThisKeyword
            )
                continue;

            const propName = left.name.getText();

            members.push({
                priority: "low",
                node,
                kind: "property",
                propName,
                default: resolveNodeValue(right, context)?.value,
                type: lazyChecked(checker, () =>
                    relaxType(checker.getTypeAtLocation(right), context),
                ),
                jsDoc: getJsDoc(statement),
                visibility: isNamePrivate(propName) ? "private" : undefined,
            });
        }

        return members;
    }

    return undefined;
}

const HTML_ELEMENT_CALLBACKS = new Set([
    "attributeChangedCallback",
    "connectedCallback",
    "disconnectedCallback",
]);

export function discoverMethods(
    node: Node,
    context: DeclarationContext,
): ComponentMethod[] | undefined {
    if (node.parent !== context.declarationNode) return undefined;

    // Static methods are out of scope.
    if (
        !(isMethodDeclaration(node) || isMethodSignatureDeclaration(node)) ||
        hasModifier(node, SyntaxKind.StaticKeyword)
    ) {
        return undefined;
    }

    const name = node.name.getText();

    if (!context.config.analyzeDefaultLib && HTML_ELEMENT_CALLBACKS.has(name)) return undefined;

    return [
        {
            jsDoc: getJsDoc(node),
            name,
            node,
            visibility: getMemberVisibilityFromNode(node),
            type: lazyChecked(context.checker, () => context.checker.getTypeAtLocation(node)),
        },
    ];
}

const EVENT_NAMES = new Set([
    "Event",
    "CustomEvent",
    "AnimationEvent",
    "ClipboardEvent",
    "DragEvent",
    "FocusEvent",
    "HashChangeEvent",
    "InputEvent",
    "KeyboardEvent",
    "MouseEvent",
    "PageTransitionEvent",
    "PopStateEvent",
    "ProgressEvent",
    "StorageEvent",
    "TouchEvent",
    "TransitionEvent",
    "UiEvent",
    "WheelEvent",
]);

/**
 * Events constructed with `new CustomEvent("name")` and friends.
 */
export function discoverEvents(
    node: Node,
    context: DeclarationContext,
): ComponentEvent[] | undefined {
    if (!isNewExpression(node)) return undefined;

    const [nameNode] = node.arguments ?? [];

    if (!nameNode || !EVENT_NAMES.has(node.expression.getText())) return undefined;

    const name = resolveNodeValue(nameNode, { ...context, strict: true })?.value;

    if (typeof name !== "string") return undefined;

    // JSDoc sits on the expression, or on the call or statement wrapping it.
    const jsDoc =
        getJsDoc(node.expression) ??
        (isCallLikeExpression(node.parent) ? getJsDoc(node.parent.parent) : undefined) ??
        (isExpressionStatement(node.parent) ? getJsDoc(node.parent) : undefined);

    return [
        {
            jsDoc,
            name,
            node,
            type: lazyChecked(context.checker, () => context.checker.getTypeAtLocation(node)),
        },
    ];
}
