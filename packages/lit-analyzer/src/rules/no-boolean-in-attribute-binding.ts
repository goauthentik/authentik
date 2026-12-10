/**
 * @file Flags booleans bound through attribute bindings, which stringify to
 *   'true' or 'false'; a '?' binding is usually intended.
 */

import { LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER } from "#constants";
import type { RuleModule } from "#rules/rule";
import { extractBindingTypes } from "#rules/util/binding-types";
import type { RuleFix } from "#types/diagnostic";
import { type HtmlNodeAttr, HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import {
    isAnyOrUnknown,
    isAssignable,
    isCheckerType,
    someConstituent,
    withStringCoercion,
} from "#typing/assignability";
import { rangeFromHtmlNodeAttr } from "#util/range";

import type { HintType } from "@goauthentik/web-component-analyzer";

const BOOLEAN: HintType = { kind: "boolean" };

function changeToBooleanBinding(htmlAttr: HtmlNodeAttr): () => RuleFix {
    return () => {
        const newName = `${LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER}${htmlAttr.name}`;

        return {
            message: `Change to '${newName}'`,
            actions: [{ kind: "changeAttributeName", htmlAttr, newName }],
        };
    };
}

const rule: RuleModule = {
    id: "no-boolean-in-attribute-binding",
    meta: { priority: "medium" },
    visitHtmlAssignment(assignment, context) {
        if (assignment.kind === HtmlNodeAttrAssignmentKind.BOOLEAN) return;

        const { htmlAttr } = assignment;

        if (htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) return;

        const { checker } = context;
        const { typeA, typeB } = extractBindingTypes(assignment, context);

        // `required=""` is a valid boolean attribute.
        if (isCheckerType(typeB) && typeB.isStringLiteralType() && typeB.value === "") return;

        const isLoose = (type: typeof typeA) => someConstituent(checker, type, isAnyOrUnknown);

        if (!isLoose(typeB) && isAssignable(checker, BOOLEAN, typeB)) {
            if (isAssignable(checker, typeA, typeB, withStringCoercion)) return;

            context.report({
                location: rangeFromHtmlNodeAttr(htmlAttr),
                message: `The value being assigned is a boolean type, but you are not using a boolean binding.`,
                fixMessage: "Change to boolean binding?",
                fix: changeToBooleanBinding(htmlAttr),
            });
        } else if (!isLoose(typeA) && isAssignable(checker, BOOLEAN, typeA)) {
            context.report({
                location: rangeFromHtmlNodeAttr(htmlAttr),
                message: `The '${htmlAttr.name}' attribute is of boolean type but you are not using a boolean binding.`,
                fixMessage: "Change to boolean binding?",
                fix: changeToBooleanBinding(htmlAttr),
            });
        }
    },
};

export default rule;
