/**
 * @file Flags legacy Polymer binding syntax.
 */

import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind, HtmlNodeKind } from "#types/html-node";
import { rangeFromHtmlNodeAttr } from "#util/range";

const LEGACY_ASSIGNMENT = /^(\[\[[^\]]+\]\]|{{[^}]+}})/;

/**
 * The Lit equivalent of a legacy attribute name like `checked?` or `class$`.
 */
function getSuggestedName(name: string): string {
    if (name.endsWith("?")) return `?${name.slice(0, -1)}`;
    if (name.endsWith("$")) return name.slice(0, -1);

    return name;
}

const rule: RuleModule = {
    id: "no-legacy-attribute",
    meta: { priority: "medium" },
    visitHtmlAttribute(htmlAttr, context) {
        if (htmlAttr.htmlNode.kind !== HtmlNodeKind.NODE) return;

        if (
            htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE &&
            htmlAttr.kind !== HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE
        ) {
            return;
        }

        const suggestedName = getSuggestedName(htmlAttr.name);

        if (suggestedName === htmlAttr.name) return;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Legacy Polymer binding syntax in attribute '${htmlAttr.name}'.`,
            fixMessage: `Did you mean '${suggestedName}'?`,
            suggestion: "Legacy Polymer binding syntax is not supported in Lit.",
        });
    },
    visitHtmlAssignment(assignment, context) {
        if (assignment.kind !== HtmlNodeAttrAssignmentKind.STRING) return;
        if (!LEGACY_ASSIGNMENT.test(assignment.value)) return;

        const { htmlAttr } = assignment;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `Legacy Polymer binding syntax in attribute '${htmlAttr.name}'.`,
            suggestion:
                'Legacy Polymer binding syntax is not supported in Lit. Instead you should use JavaScript interpolation, e.g. "attr=${foo}".',
        });
    },
};

export default rule;
