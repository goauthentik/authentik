/**
 * @file Validates that all tags are closed.
 */

import type { RuleModule } from "#rules/rule";
import { isCustomElementTagName } from "#util/is-valid-name";
import { rangeFromHtmlNode } from "#util/range";

const rule: RuleModule = {
    id: "no-unclosed-tag",
    meta: { priority: "low" },
    visitHtmlNode(htmlNode, context) {
        if (htmlNode.selfClosed || htmlNode.location.endTag) return;

        const customElement = isCustomElementTagName(htmlNode.tagName);

        context.report({
            location: rangeFromHtmlNode(htmlNode),
            message: `This tag isn't closed.${customElement ? " Custom elements cannot be self closing." : ""}`,
        });
    },
};

export default rule;
