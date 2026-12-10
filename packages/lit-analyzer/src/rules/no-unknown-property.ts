/**
 * @file Validates that property bindings target known properties.
 */

import { litAttributeModifierForTarget } from "#parse/html-data/html-tag";
import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrKind, HtmlNodeKind } from "#types/html-node";
import { suggestTargetForHtmlAttr } from "#util/attribute";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-unknown-property",
    meta: { priority: "low" },
    visitHtmlAttribute(htmlAttr, context) {
        const { htmlStore, config, definitionStore } = context;

        if (htmlAttr.htmlNode.kind !== HtmlNodeKind.NODE) return;
        if (htmlAttr.kind !== HtmlNodeAttrKind.PROPERTY) return;
        if (htmlStore.getHtmlAttrTarget(htmlAttr)) return;

        const htmlTag = htmlStore.getHtmlTag(htmlAttr.htmlNode);

        if (!htmlTag) return;

        // Public methods are writable properties, e.g. `.render=${fn}` overrides.
        const name = htmlAttr.name.toLowerCase();
        const isMethod = htmlTag.declaration?.methods.some(
            (method) =>
                method.name.toLowerCase() === name && (method.visibility ?? "public") === "public",
        );

        if (isMethod) return;

        const target = suggestTargetForHtmlAttr(htmlAttr, htmlStore);
        const modifier = target ? litAttributeModifierForTarget(target) : undefined;
        const [identifier] =
            definitionStore.getDefinitionForTagName(htmlTag.tagName)?.identifierNodes ?? [];
        const fromLibrary = identifier?.getSourceFile().isDeclarationFile ?? false;

        const suggestion = config.dontSuggestConfigChanges
            ? undefined
            : htmlTag.builtIn
              ? `This is a built in tag. Please consider disabling the 'no-unknown-property' rule.`
              : fromLibrary
                ? `If you are not the author of this component please consider disabling the 'no-unknown-property' rule.`
                : htmlTag.declaration
                  ? `Please consider adding a '@prop' tag to jsdoc on the component class or disabling the 'no-unknown-property' rule.`
                  : `Please consider disabling the 'no-unknown-property' rule.`;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Unknown property '${htmlAttr.name}'.`,
            fixMessage: target ? `Did you mean '${modifier}${target.name}'?` : undefined,
            suggestion,
            fix: target
                ? () => ({
                      message: `Change property to '${modifier}${target.name}'`,
                      actions: [
                          {
                              kind: "changeAttributeModifier",
                              newModifier: modifier ?? "",
                              htmlAttr,
                          },
                          { kind: "changeAttributeName", newName: target.name, htmlAttr },
                      ],
                  })
                : undefined,
        });
    },
};

export default rule;
