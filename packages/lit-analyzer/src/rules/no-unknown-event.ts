/**
 * @file Validates that event listener bindings target known events.
 */

import { litAttributeModifierForTarget } from "#parse/html-data/html-tag";
import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrKind, HtmlNodeKind } from "#types/html-node";
import { suggestTargetForHtmlAttr } from "#util/attribute";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-unknown-event",
    meta: { priority: "low" },
    visitHtmlAttribute(htmlAttr, context) {
        const { htmlStore, config } = context;

        if (htmlAttr.htmlNode.kind !== HtmlNodeKind.NODE) return;
        if (htmlAttr.kind !== HtmlNodeAttrKind.EVENT_LISTENER) return;
        if (htmlStore.getHtmlAttrTarget(htmlAttr)) return;

        const htmlTag = htmlStore.getHtmlTag(htmlAttr.htmlNode);

        if (!htmlTag) return;

        const target = suggestTargetForHtmlAttr(htmlAttr, htmlStore);
        const suggested = target
            ? `${litAttributeModifierForTarget(target)}${target.name}`
            : undefined;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Unknown event '${htmlAttr.name}'.`,
            fixMessage: suggested ? `Did you mean '${suggested}'?` : undefined,
            suggestion: config.dontSuggestConfigChanges
                ? `Please consider adding '@fires ${htmlTag.tagName}' to the jsdoc on a component class`
                : `Please consider adding '@fires ${htmlTag.tagName}' to the jsdoc on a component class, adding it to 'globalEvents' or disabling the 'no-unknown-event' rule.`,
            fix: suggested
                ? () => ({
                      message: `Change event to '${suggested}'`,
                      actions: [{ kind: "changeAttributeName", newName: suggested, htmlAttr }],
                  })
                : undefined,
        });
    },
};

export default rule;
