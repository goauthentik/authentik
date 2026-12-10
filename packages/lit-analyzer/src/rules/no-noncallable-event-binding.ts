/**
 * @file Validates that event listener bindings receive something callable,
 *   catching typos like `@click=${onClick()}`.
 */

import type { RuleModule } from "#rules/rule";
import { extractBindingTypes } from "#rules/util/binding-types";
import { HtmlNodeAttrKind } from "#types/html-node";
import { isEventListenerType, typeToString } from "#typing/assignability";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-noncallable-event-binding",
    meta: { priority: "high" },
    visitHtmlAssignment(assignment, context) {
        const { htmlAttr } = assignment;

        if (htmlAttr.kind !== HtmlNodeAttrKind.EVENT_LISTENER) return;

        const { typeB } = extractBindingTypes(assignment, context);

        if (isEventListenerType(context.checker, typeB)) return;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `You are setting up an event listener with a non-callable type '${typeToString(context.checker, typeB)}'`,
        });
    },
};

export default rule;
