/**
 * @file Flags `null` and `undefined` in attribute bindings, which stringify to 'null' and
 *   'undefined'.
 */

import type { RuleModule } from "#rules/rule";
import { extractBindingTypes } from "#rules/util/binding-types";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { isNull, isUndefined, someConstituent, typeToString } from "#typing/assignability";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-nullable-attribute-binding",
    meta: { priority: "high" },
    visitHtmlAssignment(assignment, context) {
        if (assignment.kind !== HtmlNodeAttrAssignmentKind.EXPRESSION) return;

        const { htmlAttr } = assignment;

        if (htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) return;

        const { checker } = context;
        const { typeB } = extractBindingTypes(assignment, context);
        const nullable = someConstituent(checker, typeB, isNull);

        if (!nullable && !someConstituent(checker, typeB, isUndefined)) return;

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message: `This attribute binds the type '${typeToString(checker, typeB)}' which can end up binding the string '${nullable ? "null" : "undefined"}'.`,
            fixMessage: "Use the 'ifDefined' directive?",
            fix: () => ({
                message: `Use the 'ifDefined' directive.`,
                actions: [
                    {
                        kind: "changeAssignment",
                        assignment,
                        newValue: `ifDefined(${assignment.expression.getText()})`,
                    },
                ],
            }),
        });
    },
};

export default rule;
