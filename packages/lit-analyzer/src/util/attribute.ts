/**
 * @file Suggests a known attribute, property or event for a misspelled binding.
 */

import type { HtmlAttrTarget } from "#parse/html-data/html-tag";
import type { HtmlStore } from "#store/html-store";
import { type HtmlNodeAttr, HtmlNodeAttrKind } from "#types/html-node";
import { findBestMatch } from "#util/find-best-match";

export function suggestTargetForHtmlAttr(
    htmlNodeAttr: HtmlNodeAttr,
    htmlStore: HtmlStore,
): HtmlAttrTarget | undefined {
    const node = htmlNodeAttr.htmlNode;
    const properties = () => htmlStore.getAllPropertiesForTag(node).values();
    const attributes = () => htmlStore.getAllAttributesForTag(node).values();
    const events = () => htmlStore.getAllEventsForTag(node).values();

    switch (htmlNodeAttr.kind) {
        case HtmlNodeAttrKind.EVENT_LISTENER:
            return findSuggestedTarget(htmlNodeAttr.name, [events]);
        case HtmlNodeAttrKind.PROPERTY:
            return findSuggestedTarget(htmlNodeAttr.name, [properties, attributes]);
        case HtmlNodeAttrKind.ATTRIBUTE:
        case HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE:
            return findSuggestedTarget(htmlNodeAttr.name, [attributes, properties]);
    }
}

/**
 * Names starting with `on` or `aria` only match their own family.
 */
function findSuggestedTarget(
    name: string,
    sources: readonly (() => Iterable<HtmlAttrTarget>)[],
): HtmlAttrTarget | undefined {
    const family = name.startsWith("on") ? "on" : name.startsWith("aria") ? "aria" : undefined;

    for (const source of sources) {
        const items = [...source()].filter((item) =>
            family
                ? item.name.startsWith(family)
                : !item.name.startsWith("on") && !item.name.startsWith("aria"),
        );
        const match = findBestMatch(name, items);

        if (match) return match;
    }

    return undefined;
}
