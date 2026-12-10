/**
 * @file Validates that non-attribute bindings always have an expression.
 */

import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { rangeFromHtmlNodeAttr } from "#util/range";

const MESSAGES: Partial<Record<HtmlNodeAttrKind, string>> = {
    [HtmlNodeAttrKind.EVENT_LISTENER]:
        "You are using an event listener binding without an expression",
    [HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE]:
        "You are using a boolean attribute binding without an expression",
    [HtmlNodeAttrKind.PROPERTY]: "You are using a property binding without an expression",
};

const rule: RuleModule = {
    id: "no-expressionless-property-binding",
    meta: { priority: "high" },
    visitHtmlAssignment(assignment, context) {
        if (
            assignment.kind !== HtmlNodeAttrAssignmentKind.STRING &&
            assignment.kind !== HtmlNodeAttrAssignmentKind.BOOLEAN
        ) {
            return;
        }

        const { htmlAttr } = assignment;
        const message = MESSAGES[htmlAttr.kind];

        if (message) context.report({ location: rangeFromHtmlNodeAttr(htmlAttr), message });
    },
};

export default rule;
