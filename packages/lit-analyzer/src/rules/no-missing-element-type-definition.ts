/**
 * @file Requires custom elements to be registered on `HTMLElementTagNameMap`.
 */

import type { RuleModule } from "#rules/rule";
import { findParent, getNodeIdentifier } from "#util/ast";
import { rangeFromNode } from "#util/range";

import { isInterfaceDeclaration, isModuleBlock } from "typescript/ast/is";

const rule: RuleModule = {
    id: "no-missing-element-type-definition",
    meta: { priority: "low" },
    visitComponentDefinition(definition, context) {
        const { file } = context;

        if (file.isDeclarationFile || !file.fileName.endsWith(".ts")) return;

        const registered = [...definition.tagNameNodes].some((node) =>
            findParent(
                node,
                (parent) =>
                    isInterfaceDeclaration(parent) &&
                    parent.parent !== undefined &&
                    isModuleBlock(parent.parent) &&
                    parent.name.getText() === "HTMLElementTagNameMap",
            ),
        );

        if (registered) return;

        const identifier = definition.declaration
            ? getNodeIdentifier(definition.declaration.node)
            : undefined;

        if (!identifier) return;

        if (context.htmlStore.getHtmlTag(definition.tagName)?.builtIn) return;

        context.report({
            location: rangeFromNode(identifier),
            message: `'${definition.tagName}' has not been registered on HTMLElementTagNameMap`,
            fix: () => ({
                message: `Register '${definition.tagName}' on HTMLElementTagNameMap`,
                actions: [
                    {
                        kind: "extendGlobalDeclaration",
                        file,
                        name: "HTMLElementTagNameMap",
                        newMembers: [`"${definition.tagName}": ${identifier.text}`],
                    },
                ],
            }),
        });
    },
};

export default rule;
