/**
 * @file Standard custom element rules: `customElements.define`, `HTMLElementTagNameMap`, class
 *   members.
 */

import type { AnalyzerContext, AnalyzerFlavor, DefinitionDiscovery } from "#analyze/context";
import { discoverEvents, discoverMembers, discoverMethods } from "#flavors/custom-element/features";
import { discoverInheritance } from "#flavors/custom-element/inheritance";
import type { ComponentEvent, ComponentMember } from "#model";
import { getInterfaceKeys, isClassLike } from "#util/ast";
import { lazyChecked } from "#util/checker";
import { getJsDoc } from "#util/js-doc";
import { resolveNodeValue } from "#util/resolve-node-value";

import type { Node } from "typescript/ast";
import {
    isCallExpression,
    isIdentifier,
    isInterfaceDeclaration,
    isPropertyAccessExpression,
    isPropertySignatureDeclaration,
} from "typescript/ast/is";

const TAG_NAME_MAPS = new Set(["HTMLElementTagNameMap", "ElementTagNameMap"]);
const EVENT_MAPS = new Set(["HTMLElementEventMap", "GlobalEventHandlersEventMap"]);

function discoverDefinitions(
    node: Node,
    { checker }: AnalyzerContext,
): DefinitionDiscovery | undefined {
    // `customElements.define("my-element", MyElement)`
    if (isCallExpression(node)) {
        const callee = node.expression;

        if (!isPropertyAccessExpression(callee) || callee.name.getText() !== "define")
            return undefined;

        let target: Node = callee.expression;

        // `window.customElements`
        if (
            isPropertyAccessExpression(target) &&
            isIdentifier(target.expression) &&
            target.expression.text === "window"
        ) {
            target = target.name;
        }

        if (!isIdentifier(target) || target.text !== "customElements") return undefined;

        const [tagNameArgument, declarationArgument] = node.arguments;
        const resolved = resolveNodeValue(tagNameArgument, { checker, strict: true });

        if (!resolved || !declarationArgument || typeof resolved.value !== "string")
            return undefined;

        const base = { tagName: resolved.value, tagNameNode: resolved.node };

        if (isIdentifier(declarationArgument)) {
            return { definitions: [{ ...base, identifierNode: declarationArgument }] };
        }

        if (isClassLike(declarationArgument) || isInterfaceDeclaration(declarationArgument)) {
            return { definitions: [{ ...base, declarationNode: declarationArgument }] };
        }

        return undefined;
    }

    // `interface HTMLElementTagNameMap { "my-button": MyButton; }`
    if (isInterfaceDeclaration(node) && TAG_NAME_MAPS.has(node.name.text)) {
        return {
            definitions: getInterfaceKeys(node, { checker }).map(
                ({ key, keyNode, identifier, declaration }) => ({
                    tagName: key,
                    tagNameNode: keyNode,
                    identifierNode: identifier,
                    declarationNode: declaration,
                }),
            ),
        };
    }

    return undefined;
}

function discoverGlobalEvents(node: Node, context: AnalyzerContext): ComponentEvent[] | undefined {
    if (!isInterfaceDeclaration(node) || !EVENT_MAPS.has(node.name.text)) return undefined;

    const events: ComponentEvent[] = [];

    for (const member of node.members) {
        if (!isPropertySignatureDeclaration(member)) continue;

        const name = resolveNodeValue(member.name, context)?.value;

        if (typeof name === "string") {
            events.push({
                node: member,
                jsDoc: getJsDoc(member),
                name,
                type: lazyChecked(context.checker, () => context.checker.getTypeAtLocation(member)),
            });
        }
    }

    return events;
}

function discoverGlobalMembers(
    node: Node,
    context: AnalyzerContext,
): ComponentMember[] | undefined {
    if (!isInterfaceDeclaration(node) || node.name.text !== "HTMLElement") return undefined;

    const members: ComponentMember[] = [];

    for (const member of node.members) {
        if (!isPropertySignatureDeclaration(member)) continue;

        const name = resolveNodeValue(member.name, context)?.value;

        if (typeof name === "string") {
            members.push({
                priority: "medium",
                node: member,
                jsDoc: getJsDoc(member),
                kind: "property",
                propName: name,
                type: lazyChecked(context.checker, () => context.checker.getTypeAtLocation(member)),
            });
        }
    }

    return members;
}

export const customElementFlavor: AnalyzerFlavor = {
    name: "custom-element",
    // Nodes in lib.dom.d.ts are skipped unless the default lib is analyzed.
    excludeNode: (node, context) =>
        context.config.analyzeDefaultLib
            ? undefined
            : node.getSourceFile().fileName.endsWith("lib.dom.d.ts"),
    discoverDefinitions,
    discoverInheritance,
    discoverFeatures: {
        member: discoverMembers,
        event: discoverEvents,
        method: discoverMethods,
    },
    discoverGlobalFeatures: {
        event: discoverGlobalEvents,
        member: discoverGlobalMembers,
    },
};
