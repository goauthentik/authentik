/**
 * @file Validates custom element tag names.
 */

import type { RuleModule } from "#rules/rule";
import { isValidCustomElementName } from "#util/is-valid-name";
import { rangeFromNode } from "#util/range";

const rule: RuleModule = {
    id: "no-invalid-tag-name",
    meta: { priority: "low" },
    visitComponentDefinition(definition, context) {
        if (definition.tagName === "" || isValidCustomElementName(definition.tagName)) return;

        const [node] = definition.tagNameNodes.size
            ? definition.tagNameNodes
            : definition.identifierNodes;
        // Built-in tags have no hyphen by design.
        const tag = context.htmlStore.getHtmlTag(definition.tagName);

        if (node && tag && !tag.builtIn) {
            context.report({
                location: rangeFromNode(node),
                message: `The tag name '${definition.tagName}' is not a valid custom element name. Remember that a hyphen (-) is required.`,
            });
        }
    },
};

export default rule;
