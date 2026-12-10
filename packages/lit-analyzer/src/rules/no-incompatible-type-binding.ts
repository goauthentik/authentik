/**
 * @file Validates that the types of a binding are assignable.
 */

import {
    LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER,
    LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
    LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
} from "#constants";
import type { RuleModule } from "#rules/rule";
import {
    isAssignableInAttributeBinding,
    isAssignableInBooleanBinding,
    isAssignableInElementBinding,
    isAssignableInPropertyBinding,
} from "#rules/util/binding-assignability";
import { extractBindingTypes } from "#rules/util/binding-types";
import { HtmlNodeAttrAssignmentKind } from "#types/html-node";

const rule: RuleModule = {
    id: "no-incompatible-type-binding",
    meta: { priority: "low" },
    visitHtmlAssignment(assignment, context) {
        const { htmlAttr } = assignment;

        if (assignment.kind === HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION) {
            isAssignableInElementBinding(
                htmlAttr,
                extractBindingTypes(assignment, context).typeB,
                context,
            );
        }

        if (!context.htmlStore.getHtmlAttrTarget(htmlAttr)) return;

        const types = extractBindingTypes(assignment, context);

        switch (htmlAttr.modifier) {
            case LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER:
                isAssignableInBooleanBinding(htmlAttr, types, context);
                break;
            case LIT_HTML_PROP_ATTRIBUTE_MODIFIER:
                isAssignableInPropertyBinding(htmlAttr, types, context);
                break;
            case LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER:
                break;
            default:
                isAssignableInAttributeBinding(htmlAttr, types, context);
        }
    },
};

export default rule;
