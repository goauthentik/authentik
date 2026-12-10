/**
 * @file Completions in HTML templates: tags, closing tags, attributes with Lit modifiers, and
 *   attribute values.
 */

import {
    LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER,
    LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
    LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
} from "#constants";
import type { LanguageContext } from "#language/context";
import {
    type DocumentPositionContext,
    getPositionContextInDocument,
} from "#language/position-context";
import type { HtmlDocument } from "#parse/document/html-document";
import {
    documentationForHtmlTag,
    documentationForTarget,
    type HtmlAttrTarget,
    type HtmlTag,
} from "#parse/html-data/html-tag";
import {
    HtmlNodeAttrAssignmentKind,
    HtmlNodeAttrKind,
    type HtmlNode,
    type HtmlNodeAttr,
} from "#types/html-node";
import type { LitCompletion } from "#types/language";
import type { DocumentOffset } from "#types/range";
import {
    type BindingType,
    constituents,
    hasFlags,
    isCheckerType,
    someConstituent,
} from "#typing/assignability";
import { isCustomElementTagName } from "#util/is-valid-name";
import { documentRangeToSFRange } from "#util/range";

import { TypeFlags } from "typescript/sync";

export function completionsAtOffset(
    document: HtmlDocument,
    offset: DocumentOffset,
    context: LanguageContext,
): LitCompletion[] {
    const position = getPositionContextInDocument(document, offset);
    const attr = document.htmlAttrNameAtOffset(offset);

    if (attr) return completionsForHtmlAttrs(document, attr.htmlNode, position, context, attr);

    const assignment = document.htmlAttrAssignmentAtOffset(offset);

    if (assignment) return completionsForHtmlAttrValues(document, assignment, position, context);

    const attrArea = document.htmlAttrAreaAtOffset(offset);

    if (attrArea) return completionsForHtmlAttrs(document, attrArea, position, context);

    if (position.beforeWord === "<" || position.beforeWord === "/") {
        return completionsForHtmlNodes(document, position, context);
    }

    return [];
}

function completionsForHtmlNodes(
    document: HtmlDocument,
    { offset, leftWord, rightWord, beforeWord, afterWord, text }: DocumentPositionContext,
    { htmlStore }: LanguageContext,
): LitCompletion[] {
    const isClosingTag = beforeWord === "/" && text[offset - leftWord.length - 2] === "<";

    if (beforeWord === "/" && !isClosingTag) return [];

    const start = offset - leftWord.length - (isClosingTag ? 2 : 0);
    const end = offset + rightWord.length + (isClosingTag && afterWord === ">" ? 1 : 0);
    const range = documentRangeToSFRange(document, { start, end });

    // `<my-element></|` offers only the tag it closes.
    if (isClosingTag && leftWord === "" && rightWord === "" && afterWord !== ">") {
        const closest = document.htmlNodeClosestToOffset(start);

        if (closest) {
            const insert = `</${closest.tagName}>`;
            const htmlTag = htmlStore.getHtmlTag(closest);

            return [
                {
                    name: insert,
                    insert,
                    kind: "enumElement",
                    importance: "high",
                    range,
                    documentation: () =>
                        htmlTag ? documentationForHtmlTag(htmlTag, { markdown: true }) : undefined,
                },
            ];
        }
    }

    return Array.from(htmlStore.getGlobalTags(), (htmlTag) =>
        tagToCompletion(htmlTag, isClosingTag, range),
    );
}

function tagToCompletion(
    htmlTag: HtmlTag,
    isClosingTag: boolean,
    range: LitCompletion["range"],
): LitCompletion {
    const isBuiltIn = !isCustomElementTagName(htmlTag.tagName);
    const hasDeclaration = htmlTag.declaration !== undefined;
    const insert = isClosingTag ? `</${htmlTag.tagName}>` : htmlTag.tagName;

    return {
        name: insert,
        insert,
        kind: isBuiltIn ? "enumElement" : hasDeclaration ? "member" : "label",
        importance: isBuiltIn ? "low" : hasDeclaration ? "high" : "medium",
        range,
        documentation: () => documentationForHtmlTag(htmlTag, { markdown: true }),
    };
}

function completionsForHtmlAttrs(
    document: HtmlDocument,
    htmlNode: HtmlNode,
    { offset, word, leftWord, rightWord }: DocumentPositionContext,
    { htmlStore, checker }: LanguageContext,
    editing?: HtmlNodeAttr,
): LitCompletion[] {
    const range = documentRangeToSFRange(document, {
        start: offset - leftWord.length,
        end: offset + rightWord.length,
    });
    const used = (modifier: HtmlNodeAttr["modifier"]) =>
        new Set(
            htmlNode.attributes
                .filter((attr) => attr !== editing && attr.modifier === modifier)
                .map((attr) => attr.name.toLowerCase()),
        );
    const make = (targets: Iterable<HtmlAttrTarget>, modifier: string, exclude: Set<string>) =>
        Array.from(targets)
            .filter((target) => !exclude.has(target.name.toLowerCase()))
            .map((target) =>
                targetToCompletion(target, modifier, htmlNode.tagName, range, checker),
            );

    switch (word[0]) {
        case LIT_HTML_PROP_ATTRIBUTE_MODIFIER:
            return make(
                htmlStore.getAllPropertiesForTag(htmlNode).values(),
                LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
                used(LIT_HTML_PROP_ATTRIBUTE_MODIFIER),
            );
        case LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER: {
            const exclude = new Set([
                ...used(LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER),
                ...used(undefined),
            ]);
            const booleans = Array.from(htmlStore.getAllAttributesForTag(htmlNode).values()).filter(
                (attr) => isAssignableToBoolean(checker, attr.getType()),
            );

            return make(booleans, LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER, exclude);
        }
        case LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER:
            return make(
                htmlStore.getAllEventsForTag(htmlNode).values(),
                LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
                used(LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER),
            );
        default:
            return make(htmlStore.getAllAttributesForTag(htmlNode).values(), "", used(undefined));
    }
}

function isAssignableToBoolean(checker: LanguageContext["checker"], type: BindingType): boolean {
    return someConstituent(checker, type, (member) => hasFlags(member, TypeFlags.BooleanLike), {
        matchAny: true,
    });
}

function targetToCompletion(
    target: HtmlAttrTarget,
    modifier: string,
    onTagName: string,
    range: LitCompletion["range"],
    checker: LanguageContext["checker"],
): LitCompletion {
    const isMember = target.fromTagName === onTagName;
    const isBuiltIn = target.builtIn;
    const name = `${modifier}${target.name}`;

    return {
        name,
        insert: name,
        kind: isBuiltIn ? "enumElement" : isMember ? "member" : "label",
        importance: isBuiltIn ? "low" : isMember ? "high" : "medium",
        range,
        documentation: () => documentationForTarget(target, { modifier, checker, markdown: true }),
    };
}

function completionsForHtmlAttrValues(
    document: HtmlDocument,
    htmlAttr: HtmlNodeAttr,
    { offset, leftWord, rightWord }: DocumentPositionContext,
    { htmlStore, checker }: LanguageContext,
): LitCompletion[] {
    if (htmlAttr.kind === HtmlNodeAttrKind.EVENT_LISTENER) return [];
    if (htmlAttr.assignment?.kind === HtmlNodeAttrAssignmentKind.EXPRESSION) return [];

    const range = documentRangeToSFRange(document, {
        start: offset - leftWord.length,
        end: offset + rightWord.length,
    });

    if (htmlAttr.name === "slot" && htmlAttr.htmlNode.parent) {
        const slots = Array.from(htmlStore.getAllSlotsForTag(htmlAttr.htmlNode.parent).values());

        if (slots.length > 0) {
            return slots.map((slot) => ({
                name: slot.name || " ",
                insert: slot.name,
                kind: "enumElement",
                range,
                documentation: () => slot.description,
            }));
        }
    }

    const target = htmlStore.getHtmlAttrTarget(htmlAttr);

    if (!target) return [];

    const options = new Set<string>();

    for (const member of constituents(checker, target.getType())) {
        if (isCheckerType(member)) {
            if (member.isStringLiteralType() || member.isNumberLiteralType()) {
                options.add(String(member.value));
            }
        } else if (member.kind === "literal") {
            options.add(String(member.value));
        }
    }

    return Array.from(options, (option) => ({
        name: option,
        insert: option,
        kind: "enumElement",
        range,
    }));
}
