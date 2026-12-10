/**
 * @file Reading LitElement property options from decorators and `static properties`.
 */

import type { HintType, LitElementPropertyConfig } from "#model";
import { getDecorators } from "#util/ast";
import { resolveNodeValue, type ResolveNodeValueContext } from "#util/resolve-node-value";

import type { CallExpression, Node, PropertyAssignment } from "typescript/ast";
import {
    isCallExpression,
    isIdentifier,
    isObjectLiteralExpression,
    isPropertyAssignment,
} from "typescript/ast/is";

export type LitPropertyDecoratorKind = "property" | "internalProperty" | "state";

const DECORATOR_KINDS = new Set<string>(["property", "internalProperty", "state"]);

export function getLitPropertyDecorator(
    node: Node,
): { expression: CallExpression; kind: LitPropertyDecoratorKind } | undefined {
    for (const { expression } of getDecorators(node)) {
        if (isCallExpression(expression) && isIdentifier(expression.expression)) {
            const kind = expression.expression.text;

            if (DECORATOR_KINDS.has(kind))
                return { expression, kind: kind as LitPropertyDecoratorKind };
        }
    }

    return undefined;
}

/**
 * The config of a `@property()`, `@state()` or `@internalProperty()` decorator.
 */
export function getLitPropertyDecoratorConfig(
    node: Node,
    context: ResolveNodeValueContext,
): LitElementPropertyConfig | undefined {
    const decorator = getLitPropertyDecorator(node);

    if (!decorator) return undefined;

    const config: LitElementPropertyConfig = { node: { decorator: decorator.expression } };

    if (decorator.kind !== "property") {
        config.attribute = false;
        config.state = true;
    }

    const [configNode] = decorator.expression.arguments;
    const resolved = configNode && resolveNodeValue(configNode, context);

    return resolved ? getLitPropertyOptions(resolved.node, resolved.value, config) : config;
}

const CONSTRUCTOR_TYPES: Record<string, HintType> = {
    String: { kind: "string" },
    StringConstructor: { kind: "string" },
    Number: { kind: "number" },
    NumberConstructor: { kind: "number" },
    Boolean: { kind: "boolean" },
    BooleanConstructor: { kind: "boolean" },
    Array: { kind: "array", element: { kind: "any" } },
    ArrayConstructor: { kind: "array", element: { kind: "any" } },
    Object: { kind: "object" },
    ObjectConstructor: { kind: "object" },
};

/**
 * The type of a `type: Number` option; unknown constructors keep their source text.
 */
export function getLitPropertyType(node: Node): HintType | string {
    return (
        (isIdentifier(node) &&
            Object.hasOwn(CONSTRUCTOR_TYPES, node.text) &&
            CONSTRUCTOR_TYPES[node.text]) ||
        node.getText()
    );
}

function findAssignment(node: Node, name: string): PropertyAssignment | undefined {
    if (!isObjectLiteralExpression(node)) return undefined;

    return node.properties.find(
        (property): property is PropertyAssignment =>
            isPropertyAssignment(property) &&
            isIdentifier(property.name) &&
            property.name.text === name,
    );
}

/**
 * Read lit property options from an object literal and its resolved value.
 */
export function getLitPropertyOptions(
    node: Node,
    object: unknown,
    existing: LitElementPropertyConfig = {},
): LitElementPropertyConfig {
    const result: LitElementPropertyConfig = { ...existing };
    let attributeNode: Node | undefined;
    let typeNode: Node | undefined;

    if (typeof object === "object" && object !== null && !Array.isArray(object)) {
        const options = object as Record<string, unknown>;

        if (Object.hasOwn(options, "converter") && options.converter !== undefined)
            result.hasConverter = true;
        if (Object.hasOwn(options, "reflect") && options.reflect !== undefined)
            result.reflect = options.reflect === true;
        if (Object.hasOwn(options, "state") && options.state !== undefined)
            result.state = options.state === true;
        if (Object.hasOwn(options, "value")) result.default = options.value;

        if (typeof options.attribute === "boolean" || typeof options.attribute === "string") {
            result.attribute = options.attribute;
            attributeNode = findAssignment(node, "attribute")?.initializer;
        }
    }

    const typeAssignment = findAssignment(node, "type");

    if (typeAssignment) {
        typeNode = typeAssignment.initializer;
        result.type = getLitPropertyType(typeAssignment.initializer);
    }

    return { ...result, node: { ...result.node, attribute: attributeNode, type: typeNode } };
}
