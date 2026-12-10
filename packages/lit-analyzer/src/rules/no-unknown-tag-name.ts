/**
 * @file Validates that every tag in a template is defined.
 */

import type { RuleModule } from "#rules/rule";
import { HtmlNodeKind } from "#types/html-node";
import { findBestStringMatch } from "#util/find-best-match";
import { rangeFromHtmlNode } from "#util/range";

const rule: RuleModule = {
    id: "no-unknown-tag-name",
    meta: { priority: "low" },
    visitHtmlNode(htmlNode, context) {
        const { htmlStore, config } = context;

        if (htmlNode.kind !== HtmlNodeKind.NODE) return;
        if (htmlStore.getHtmlTag(htmlNode)) return;

        const suggestedName = findBestStringMatch(
            htmlNode.tagName,
            Array.from(htmlStore.getGlobalTags(), (tag) => tag.tagName),
        );

        let suggestion = `Check that you've imported the element, and that it's declared on the HTMLElementTagNameMap.`;

        if (!config.dontSuggestConfigChanges) {
            suggestion += ` If it can't be imported, consider adding it to the 'globalTags' plugin configuration or disabling the 'no-unknown-tag' rule.`;
        }

        context.report({
            location: rangeFromHtmlNode(htmlNode),
            message: `Unknown tag <${htmlNode.tagName}>.`,
            fixMessage: suggestedName ? `Did you mean <${suggestedName}>?` : undefined,
            suggestion,
            fix: suggestedName
                ? () => ({
                      message: `Change tag name to '${suggestedName}'`,
                      actions: [{ kind: "changeTagName", htmlNode, newName: suggestedName }],
                  })
                : undefined,
        });
    },
};

export default rule;
