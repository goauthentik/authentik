/**
 * @file Validates that attribute bindings target known attributes.
 */

import { litAttributeModifierForTarget } from "#parse/html-data/html-tag";
import type { RuleModule } from "#rules/rule";
import { tagOrigin } from "#rules/util/suggestion";
import type { RuleFix } from "#types/diagnostic";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind, HtmlNodeKind } from "#types/html-node";
import { suggestTargetForHtmlAttr } from "#util/attribute";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-unknown-attribute",
    meta: { priority: "low" },
    visitHtmlAttribute(htmlAttr, context) {
        const { htmlStore, config } = context;

        // Style and SVG data is incomplete.
        if (htmlAttr.htmlNode.kind !== HtmlNodeKind.NODE) return;

        if (
            htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE &&
            htmlAttr.kind !== HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE
        ) {
            return;
        }

        if (htmlStore.getHtmlAttrTarget(htmlAttr)) return;

        const htmlTag = htmlStore.getHtmlTag(htmlAttr.htmlNode);

        if (!htmlTag) return;
        if (htmlAttr.name.startsWith("data-")) return;
        if (htmlAttr.assignment?.kind === HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION) return;

        const suggested = suggestTargetForHtmlAttr(htmlAttr, htmlStore);
        const modifier = suggested ? litAttributeModifierForTarget(suggested) : undefined;
        const origin = tagOrigin(htmlTag, context);

        const suggestion = config.dontSuggestConfigChanges
            ? `Please consider using a data-* attribute.`
            : origin.builtIn
              ? `This is a built in tag. Please consider using a 'data-*' attribute, adding the attribute to 'globalAttributes' or disabling the 'no-unknown-attribute' rule.`
              : origin.fromLibrary
                ? `If you are not the author of this component please consider using a 'data-*' attribute, adding the attribute to 'globalAttributes' or disabling the 'no-unknown-attribute' rule.`
                : origin.hasDeclaration
                  ? `Please consider adding it as an attribute on the component, adding '@attr' tag to jsdoc on the component class or using a 'data-*' attribute instead.`
                  : `Please consider using a 'data-*' attribute.`;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Unknown attribute '${htmlAttr.name}'.`,
            fixMessage: suggested ? `Did you mean '${modifier}${suggested.name}'?` : undefined,
            suggestion,
            fix: () => {
                const fixes: RuleFix[] = [
                    {
                        message: `Change attribute to 'data-${htmlAttr.name}'`,
                        actions: [
                            {
                                kind: "changeAttributeName",
                                newName: `data-${htmlAttr.name}`,
                                htmlAttr,
                            },
                        ],
                    },
                ];

                if (suggested) {
                    fixes.push({
                        message: `Change attribute to '${modifier}${suggested.name}'`,
                        actions: [
                            { kind: "changeAttributeName", newName: suggested.name, htmlAttr },
                            {
                                kind: "changeAttributeModifier",
                                newModifier: modifier ?? "",
                                htmlAttr,
                            },
                        ],
                    });
                }

                return fixes;
            },
        });
    },
};

export default rule;
