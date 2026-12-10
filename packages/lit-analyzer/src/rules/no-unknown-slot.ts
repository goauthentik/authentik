/**
 * @file Validates `slot` attributes against the slots a parent declares.
 */

import type { RuleModule } from "#rules/rule";
import { HtmlNodeAttrAssignmentKind, HtmlNodeAttrKind } from "#types/html-node";
import { rangeFromHtmlNode, rangeFromHtmlNodeAttr } from "#util/range";

const rule: RuleModule = {
    id: "no-unknown-slot",
    meta: { priority: "high" },
    visitHtmlNode(htmlNode, context) {
        const { parent } = htmlNode;

        if (!parent) return;

        const slots = [...context.htmlStore.getAllSlotsForTag(parent.tagName).values()];

        if (slots.length === 0) return;
        if (slots.some((slot) => slot.name === "")) return;
        if (htmlNode.attributes.some((attr) => attr.name === "slot")) return;

        const names = slots.map((slot) => slot.name);

        context.report({
            location: rangeFromHtmlNode(htmlNode),
            message: `Missing slot attribute. Parent element <${parent.tagName}> only allows named slots as children.`,
            fixMessage: `Add slot attribute with: ${names.map((n) => `'${n}'`).join(" | ")}?`,
            fix: () =>
                names.map((name) => ({
                    message: `Add slot attribute for '${name}'.`,
                    actions: [{ kind: "addAttribute", htmlNode, name: "slot", value: `"${name}"` }],
                })),
        });
    },
    visitHtmlAssignment(assignment, context) {
        const { htmlAttr } = assignment;

        if (htmlAttr.name !== "slot" || htmlAttr.kind !== HtmlNodeAttrKind.ATTRIBUTE) return;
        if (assignment.kind !== HtmlNodeAttrAssignmentKind.STRING) return;

        const { parent } = htmlAttr.htmlNode;

        if (!parent) return;

        const parentTag = context.htmlStore.getHtmlTag(parent.tagName);

        if (!parentTag || parentTag.slots.length === 0) return;

        const slotName = assignment.value;
        const validSlots = [...context.htmlStore.getAllSlotsForTag(parentTag.tagName).values()];

        if (validSlots.some((slot) => slot.name === slotName)) return;

        const names = validSlots.map((slot) => slot.name);

        context.report({
            location: rangeFromHtmlNodeAttr(htmlAttr),
            message:
                names.length === 1 && names[0] === ""
                    ? `Invalid slot name '${slotName}'. Only the unnamed slot is valid for <${parentTag.tagName}>`
                    : `Invalid slot name '${slotName}'. Valid slot names for <${parentTag.tagName}> are: ${names.map((n) => `'${n}'`).join(" | ")}`,
        });
    },
};

export default rule;
