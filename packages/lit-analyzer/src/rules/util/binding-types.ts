/**
 * @file The target (typeA) and value (typeB) types of a binding.
 */

import type { RuleModuleContext } from "#rules/rule";
import { getDirective } from "#rules/util/directive";
import {
    type HtmlNodeAttrAssignment,
    HtmlNodeAttrAssignmentKind,
    HtmlNodeAttrKind,
} from "#types/html-node";
import type { BindingType } from "#typing/assignability";

import type { Expression } from "typescript/ast";
import type { Checker } from "typescript/sync";

export interface BindingTypes {
    /**
     * The type the attribute, property or event accepts.
     */
    typeA: BindingType;
    /**
     * The type of the assigned value.
     */
    typeB: BindingType;
}

const cache = new WeakMap<HtmlNodeAttrAssignment, BindingTypes>();

export function extractBindingTypes(
    assignment: HtmlNodeAttrAssignment,
    context: RuleModuleContext,
): BindingTypes {
    const cached = cache.get(assignment);

    if (cached) return cached;

    const target = context.htmlStore.getHtmlAttrTarget(assignment.htmlAttr);
    const typeA: BindingType = target ? target.getType() : { kind: "any" };
    const typeB =
        getDirective(assignment, context)?.actualType?.() ??
        inferTypeFromAssignment(assignment, context.checker);

    const result = { typeA, typeB };

    cache.set(assignment, result);

    return result;
}

export function inferTypeFromAssignment(
    assignment: HtmlNodeAttrAssignment,
    checker: Checker,
): BindingType {
    switch (assignment.kind) {
        case HtmlNodeAttrAssignmentKind.STRING:
            return checker.getStringLiteralType(assignment.value);
        case HtmlNodeAttrAssignmentKind.BOOLEAN:
            return checker.getTrueType();
        case HtmlNodeAttrAssignmentKind.ELEMENT_EXPRESSION:
        case HtmlNodeAttrAssignmentKind.EXPRESSION:
            return checker.getTypeAtLocation(assignment.expression);
        case HtmlNodeAttrAssignmentKind.MIXED: {
            // Event bindings only use the first expression.
            if (assignment.htmlAttr.kind === HtmlNodeAttrKind.EVENT_LISTENER) {
                const expression = assignment.values.find(
                    (value): value is Expression => typeof value !== "string",
                );

                if (expression) return checker.getTypeAtLocation(expression);
            }

            return checker.getStringType();
        }
    }
}
