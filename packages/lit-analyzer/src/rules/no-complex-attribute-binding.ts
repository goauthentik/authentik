/**
 * @file Flags non-primitive values in attribute bindings, which stringify to "[object Object]".
 */

import type { RuleModule } from "#rules/rule";
import { isAssignableBindingUnderSecuritySystem } from "#rules/util/binding-assignability";
import { extractBindingTypes } from "#rules/util/binding-types";
import type { RuleFix } from "#types/diagnostic";
import { type HtmlNodeAttr, HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { canBePrimitive, constituents, isLitDirective, typeToString } from "#typing/assignability";
import { rangeFromHtmlNodeAttr } from "#util/range";

const NEW_MODIFIER = ".";

function usePropertyBinding(htmlAttr: HtmlNodeAttr): () => RuleFix {
    return () => ({
        message: `Use '${NEW_MODIFIER}' modifier instead`,
        actions: [{ kind: "changeAttributeModifier", htmlAttr, newModifier: NEW_MODIFIER }],
    });
}

const rule: RuleModule = {
    id: "no-complex-attribute-binding",
    meta: { priority: "medium" },
    visitHtmlAssignment(assignment, context) {
        const { htmlAttr } = assignment;

        if (htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) return;
        if (assignment.kind === HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION) return;

        const { checker } = context;
        const types = extractBindingTypes(assignment, context);
        const { typeA, typeB } = types;

        // Directives are functions but valid in attribute bindings.
        if (constituents(checker, typeB).some((member) => isLitDirective(member, checker))) return;

        if (!canBePrimitive(checker, typeB)) {
            // The security system decides whether complex values are allowed.
            if (isAssignableBindingUnderSecuritySystem(htmlAttr, types, context) !== undefined) {
                return;
            }

            context.report({
                location: rangeFromHtmlNodeAttr(htmlAttr),
                message: `You are binding a non-primitive type '${typeToString(checker, typeB)}'. This could result in binding the string "[object Object]".`,
                fixMessage: `Use '${NEW_MODIFIER}' binding instead?`,
                fix: usePropertyBinding(htmlAttr),
            });
        } else if (!canBePrimitive(checker, typeA)) {
            context.report({
                location: rangeFromHtmlNodeAttr(htmlAttr),
                message: `You are assigning the primitive '${typeToString(checker, typeB)}' to a non-primitive type '${typeToString(checker, typeA)}'.`,
                fixMessage: `Use '${NEW_MODIFIER}' binding instead?`,
                fix: usePropertyBinding(htmlAttr),
            });
        }
    },
};

export default rule;
