/**
 * @file Validates that built-in directives are used in bindings they support.
 */

import type { RuleModule } from "#rules/rule";
import { getDirective } from "#rules/util/directive";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { isAssignable } from "#typing/assignability";
import { rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-invalid-directive-binding",
    meta: { priority: "high" },
    visitHtmlAssignment(assignment, context) {
        const { htmlAttr } = assignment;

        if (assignment.kind !== HtmlNodeAttrAssignmentKind.EXPRESSION) return;

        const directive = getDirective(assignment, context);

        if (!directive) return;

        const report = (message: string) =>
            context.report({ location: rangeFromHtmlNodeAttr(htmlAttr), message });

        if (typeof directive.kind !== "string") {
            // User-defined directives need no further checks unless they declare a rendered type.
            if (!directive.actualType) context.break();

            return;
        }

        switch (directive.kind) {
            case "ifDefined":
                if (directive.args.length === 1 && htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) {
                    report(`The 'ifDefined' directive has no effect here.`);
                }
                break;

            case "live":
                if (htmlAttr.kind === HtmlNodeAttrKind.ATTRIBUTE) {
                    const typeB = directive.actualType?.();

                    if (typeB && !isAssignable(context.checker, { kind: "string" }, typeB)) {
                        report(
                            `If you use the 'live' directive in an attribute binding, make sure that only strings are passed in, or the binding will update every render`,
                        );
                    }
                } else if (htmlAttr.kind === HtmlNodeAttrKind.EVENT_LISTENER) {
                    report(
                        `The 'live' directive can only be used in attribute and property bindings`,
                    );
                }
                break;

            case "classMap":
                if (htmlAttr.name !== "class" || htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) {
                    report(
                        `The 'classMap' directive can only be used in an attribute binding for the 'class' attribute`,
                    );
                }
                break;

            case "styleMap":
                if (htmlAttr.name !== "style" || htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) {
                    report(
                        `The 'styleMap' directive can only be used in an attribute binding for the 'style' attribute`,
                    );
                }
                break;

            case "unsafeHTML":
            case "unsafeSVG":
            case "cache":
            case "repeat":
            case "templateContent":
            case "asyncReplace":
            case "asyncAppend":
                // Assignments are never text bindings.
                report(`The '${directive.kind}' directive can only be used within a text binding.`);
                break;
        }
    },
};

export default rule;
