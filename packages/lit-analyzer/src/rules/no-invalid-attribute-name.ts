/**
 * @file Validates attribute names declared on components.
 */

import type { RuleModule } from "#rules/rule";
import { isValidAttributeName } from "#util/is-valid-name";
import { rangeFromNode } from "#util/range";

import type { Node } from "typescript/ast";

const rule: RuleModule = {
    id: "no-invalid-attribute-name",
    meta: { priority: "low" },
    visitComponentMember(member, context) {
        let attrName: string | undefined;
        let attrNameNode: Node | undefined;

        if (member.kind === "attribute") {
            attrName = member.attrName;
            attrNameNode = member.node;
        } else if (typeof member.meta?.attribute === "string") {
            attrName = member.meta.attribute;
            attrNameNode = member.meta.node?.attribute ?? member.node;
        }

        if (
            attrName !== undefined &&
            attrNameNode &&
            attrNameNode.getSourceFile().fileName === context.file.fileName &&
            !isValidAttributeName(attrName)
        ) {
            context.report({
                location: rangeFromNode(attrNameNode),
                message: `'${attrName}' is not a valid attribute name.`,
            });
        }
    },
};

export default rule;
