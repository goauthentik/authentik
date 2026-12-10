/**
 * @file LitElement rules: `@customElement`, `@property`/`@state`, `static properties`.
 */

import type {
    AnalyzerContext,
    AnalyzerFlavor,
    DeclarationContext,
    DefinitionDiscovery,
} from "#analyze/context";
import {
    getLitPropertyDecoratorConfig,
    getLitPropertyOptions,
    getLitPropertyType,
} from "#flavors/lit-element/property-config";
import type {
    ComponentMember,
    ComponentMethod,
    LitElementPropertyConfig,
    MemberType,
} from "#model";
import {
    getDecorators,
    getMemberVisibilityFromNode,
    getModifiersFromNode,
    getNodeIdentifier,
    getNodeName,
    hasModifier,
} from "#util/ast";
import { lazyChecked } from "#util/checker";
import { getJsDoc, getJsDocTypeText } from "#util/js-doc";
import { resolveNodeValue } from "#util/resolve-node-value";
import { camelToDashCase, isNamePrivate } from "#util/text";
import { parseJsDocTypeExpression } from "#util/type";

import { type Node, type ReturnStatement, SyntaxKind } from "typescript/ast";
import {
    isCallExpression,
    isClassDeclaration,
    isGetAccessorDeclaration,
    isIdentifier,
    isObjectLiteralExpression,
    isPropertyAssignment,
    isPropertyDeclaration,
    isPropertySignatureDeclaration,
    isReturnStatement,
    isSetAccessorDeclaration,
} from "typescript/ast/is";

function discoverDefinitions(
    node: Node,
    { checker }: AnalyzerContext,
): DefinitionDiscovery | undefined {
    if (!isClassDeclaration(node)) return undefined;

    // `@customElement("my-element")`
    for (const { expression } of getDecorators(node)) {
        if (!isCallExpression(expression) || !isIdentifier(expression.expression)) continue;
        if (expression.expression.text !== "customElement") continue;

        const resolved = resolveNodeValue(expression.arguments[0], { checker, strict: true });

        if (resolved && typeof resolved.value === "string") {
            return {
                definitions: [
                    {
                        tagName: resolved.value,
                        tagNameNode: resolved.node,
                        identifierNode: getNodeIdentifier(node),
                    },
                ],
            };
        }
    }

    return undefined;
}

/**
 * Polymer lowercases and dashes attribute names; detect it from `@polymer` or a Polymer base class.
 */
function inPolymerContext(context: DeclarationContext): boolean {
    const key = `isPolymerFlavorContext:${context.sourceFile.fileName}`;

    if (context.cache.general.has(key)) return context.cache.general.get(key) as boolean;

    const declaration = context.getDeclaration();
    const result =
        !!declaration.jsDoc?.tags?.some(
            (tag) => tag.tag === "polymer" || tag.tag === "polymerElement",
        ) ||
        declaration.heritageClauses.some((clause) =>
            ["PolymerElement", "Polymer.Element"].includes(clause.identifier.getText()),
        );

    context.cache.general.set(key, result);

    return result;
}

function getLitAttributeName(
    propName: string,
    config: LitElementPropertyConfig,
    context: DeclarationContext,
): string | undefined {
    if (config.attribute === false) return undefined;

    const attrName = typeof config.attribute === "string" ? config.attribute : propName;

    return inPolymerContext(context) ? camelToDashCase(attrName).toLowerCase() : attrName;
}

function parsePropertyDecorator(
    node: Node & { name: Node },
    context: DeclarationContext,
): ComponentMember[] | undefined {
    const config = getLitPropertyDecoratorConfig(node, context);

    if (!config) return undefined;

    const propName = node.name.getText();
    const attrName = getLitAttributeName(propName, config, context);
    const initializer = isPropertyDeclaration(node) ? node.initializer : undefined;
    const resolved = initializer ? resolveNodeValue(initializer, context) : undefined;

    return [
        {
            priority: "high",
            kind: "property",
            propName,
            attrName,
            type: lazyChecked(context.checker, () => context.checker.getTypeAtLocation(node)),
            node,
            default: resolved ? resolved.value : initializer?.getText(),
            jsDoc: getJsDoc(node),
            meta: config,
            visibility: getMemberVisibilityFromNode(node),
            reflect: config.reflect ? "both" : attrName === undefined ? undefined : "to-property",
            modifiers: getModifiersFromNode(node),
        },
    ];
}

/**
 * `static get properties() { return { myProp: { type: String } }; }`
 */
function parseStaticProperties(
    statement: ReturnStatement,
    context: DeclarationContext,
): ComponentMember[] {
    const object = statement.expression;

    if (!object || !isObjectLiteralExpression(object)) return [];

    const members: ComponentMember[] = [];

    for (const property of object.properties) {
        const name = (property as { name?: Node }).name;
        const propName = name && isIdentifier(name) ? name.text : undefined;

        if (propName === undefined) continue;

        let config: LitElementPropertyConfig = {};

        if (isPropertyAssignment(property)) {
            // Polymer allows `myProp: String` shorthand.
            if (inPolymerContext(context) && !isObjectLiteralExpression(property.initializer)) {
                config = { type: getLitPropertyType(property.initializer) };
            } else {
                const resolved = resolveNodeValue(property.initializer, context);

                if (resolved) config = getLitPropertyOptions(resolved.node, resolved.value, config);
            }
        }

        const attrName = getLitAttributeName(propName, config, context);
        const jsDoc = getJsDoc(property);

        members.push({
            priority: "high",
            kind: "property",
            type: lazyChecked(context.checker, (): MemberType => {
                const typeText = jsDoc && getJsDocTypeText(jsDoc);

                if (typeText) return parseJsDocTypeExpression(typeText, context);

                return typeof config.type === "object" ? config.type : { kind: "any" };
            }),
            propName,
            attrName: config.attribute === false ? undefined : attrName,
            jsDoc,
            node: property,
            meta: config,
            default: config.default,
            reflect: config.reflect ? "both" : attrName === undefined ? undefined : "to-property",
            visibility: isNamePrivate(propName) ? "private" : undefined,
        });
    }

    return members;
}

function discoverMembers(node: Node, context: DeclarationContext): ComponentMember[] | undefined {
    if (node.parent !== context.declarationNode) return undefined;

    if (isGetAccessorDeclaration(node) && hasModifier(node, SyntaxKind.StaticKeyword)) {
        if (node.name.getText() !== "properties" || !node.body) return undefined;

        const statement = node.body.statements.find(isReturnStatement);

        return statement ? parseStaticProperties(statement, context) : undefined;
    }

    if (
        isSetAccessorDeclaration(node) ||
        isGetAccessorDeclaration(node) ||
        isPropertyDeclaration(node) ||
        isPropertySignatureDeclaration(node)
    ) {
        return parsePropertyDecorator(node, context);
    }

    return undefined;
}

const PROTECTED_METHODS = new Set([
    "render",
    "requestUpdate",
    "firstUpdated",
    "updated",
    "update",
    "shouldUpdate",
    "hasUpdated",
    "updateComplete",
]);

export const litElementFlavor: AnalyzerFlavor = {
    name: "lit-element",
    // LitElement's own base classes are skipped unless dependencies are analyzed.
    excludeNode: (node, context) => {
        if (context.config.analyzeDependencies) return undefined;

        const name = getNodeName(node);

        if (name !== undefined) return name === "LitElement" || name === "UpdatingElement";

        const fileName = node.getSourceFile().fileName;

        return fileName.includes("/lit-element.") || fileName.endsWith("/updating-element.");
    },
    discoverDefinitions,
    discoverFeatures: { member: discoverMembers },
    refineFeature: {
        method: (method: ComponentMethod) =>
            PROTECTED_METHODS.has(method.name) ? { ...method, visibility: "protected" } : method,
    },
};
