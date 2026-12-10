/**
 * @file Flags bindings directly followed by a character that suggests a typo,
 *   like `value=${val}'` or `value=${val}}`.
 */

import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { rangeFromHtmlNodeAttr } from "#util/range";

const CONTROL_CHARACTERS = ["'", '"', "}", "/"];

const rule: RuleModule = {
    id: "no-unintended-mixed-binding",
    meta: { priority: "high" },
    visitHtmlAssignment(assignment, context) {
        if (assignment.kind !== HtmlNodeAttrAssignmentKind.MIXED) return;
        if (assignment.values.length !== 2) return;
        // Event bindings only use the first expression.
        if (assignment.htmlAttr.kind === HtmlNodeAttrKind.EVENT_LISTENER) return;

        const trailing = assignment.values[1];

        if (typeof trailing !== "string" || !CONTROL_CHARACTERS.includes(trailing)) return;

        const quote = trailing === "'" ? '"' : "'";

        context.report({
            location: rangeFromHtmlNodeAttr(assignment.htmlAttr),
            message:
                trailing === "/"
                    ? `This binding is directly followed by a '/' which is probably unintended.`
                    : `This binding is directly followed by an unmatched ${quote}${trailing}${quote} which is probably unintended.`,
        });
    },
};

export default rule;
