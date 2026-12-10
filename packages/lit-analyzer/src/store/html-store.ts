/**
 * @file Merges HTML data from built-in, user and declared sources and answers
 *   lookups for tags and their attributes, properties, events, slots and CSS hooks.
 */

import {
    type HtmlAttr,
    type HtmlAttrTarget,
    type HtmlCssPart,
    type HtmlCssProperty,
    type HtmlDataCollection,
    type HtmlEvent,
    type HtmlMember,
    type HtmlProp,
    type HtmlSlot,
    type HtmlTag,
    mergeCssParts,
    mergeCssProperties,
    mergeHtmlAttrs,
    mergeHtmlEvents,
    mergeHtmlProps,
    mergeHtmlSlots,
    mergeHtmlTags,
} from "#parse/html-data/html-tag";
import {
    type HtmlNode,
    type HtmlNodeAttr,
    HtmlNodeAttrKind,
    type IHtmlNodeAttr,
    type IHtmlNodeAttrEventListener,
    type IHtmlNodeAttrProp,
    type IHtmlNodeBooleanAttribute,
} from "#types/html-node";
import type { BindingType } from "#typing/assignability";

/**
 * Sources in merge order; later sources win when names collide.
 */
export const HtmlDataSourceKind = {
    DECLARED: 0,
    USER: 1,
    BUILT_IN: 2,
    BUILT_IN_DECLARED: 3,
} as const;

export type HtmlDataSourceKind = (typeof HtmlDataSourceKind)[keyof typeof HtmlDataSourceKind];

type GlobalKey = keyof Required<HtmlDataCollection>["global"];

interface DataSource {
    tags: Map<string, HtmlTag>;
    global: { [K in GlobalKey]: Map<string, NonNullable<HtmlDataCollection["global"][K]>[number]> };
}

function createDataSource(): DataSource {
    return {
        tags: new Map(),
        global: {
            attributes: new Map(),
            properties: new Map(),
            events: new Map(),
            slots: new Map(),
            cssParts: new Map(),
            cssProperties: new Map(),
        },
    };
}

const GLOBAL_MERGERS: { [K in GlobalKey]: (items: never[]) => unknown[] } = {
    attributes: mergeHtmlAttrs,
    properties: mergeHtmlProps,
    events: mergeHtmlEvents,
    slots: mergeHtmlSlots,
    cssParts: mergeCssParts,
    cssProperties: mergeCssProperties,
};

/**
 * Names are lowercased because parse5 does not preserve case.
 */
const key = (name: string): string => name.toLowerCase();

const tagNameOf = (node: HtmlNode | string): string =>
    typeof node === "string" ? node : node.tagName;

export class HtmlStore {
    #sources: DataSource[] = Object.values(HtmlDataSourceKind).map(createDataSource);
    #combined: DataSource | undefined;
    #subclassExtensions = new Map<string, HtmlTag>();
    #related = {
        attrs: new Map<string, ReadonlyMap<string, HtmlAttr>>(),
        props: new Map<string, ReadonlyMap<string, HtmlProp>>(),
        events: new Map<string, ReadonlyMap<string, HtmlEvent>>(),
        slots: new Map<string, ReadonlyMap<string, HtmlSlot>>(),
        cssParts: new Map<string, ReadonlyMap<string, HtmlCssPart>>(),
        cssProperties: new Map<string, ReadonlyMap<string, HtmlCssProperty>>(),
    };

    public absorbCollection(collection: HtmlDataCollection, kind: HtmlDataSourceKind): void {
        const source = this.#sources[kind]!;

        for (const tag of collection.tags) source.tags.set(key(tag.tagName), tag);

        for (const name of Object.keys(source.global) as GlobalKey[]) {
            const map = source.global[name] as Map<string, { name: string }>;

            for (const item of collection.global[name] ?? []) map.set(key(item.name), item);
        }

        this.#invalidate();
    }

    /**
     * Drop everything absorbed from one source.
     */
    public clearSource(kind: HtmlDataSourceKind): void {
        this.#sources[kind] = createDataSource();
        this.#invalidate();
    }

    public absorbSubclassExtension(name: string, extension: HtmlTag): void {
        this.#subclassExtensions.set(name, extension);
        this.#invalidate();
    }

    #invalidate(): void {
        this.#combined = undefined;

        for (const cache of Object.values(this.#related)) cache.clear();
    }

    get #data(): DataSource {
        if (this.#combined) return this.#combined;

        const combined = createDataSource();
        const tagNames = new Set(this.#sources.flatMap((source) => [...source.tags.keys()]));

        for (const tagName of tagNames) {
            const tags = this.#sources.flatMap((source) => source.tags.get(tagName) ?? []);
            const [merged] = tags.length === 1 ? tags : mergeHtmlTags(tags);

            if (merged) combined.tags.set(tagName, merged);
        }

        for (const name of Object.keys(combined.global) as GlobalKey[]) {
            const names = new Set(
                this.#sources.flatMap((source) => [...source.global[name].keys()]),
            );
            const target = combined.global[name] as Map<string, unknown>;

            for (const itemName of names) {
                const items = this.#sources.flatMap(
                    (source) => (source.global[name] as Map<string, never>).get(itemName) ?? [],
                );
                const [merged] = items.length === 1 ? items : GLOBAL_MERGERS[name](items);

                if (merged) target.set(itemName, merged);
            }
        }

        this.#combined = combined;

        return combined;
    }

    public getHtmlTag(htmlNode: HtmlNode | string): HtmlTag | undefined {
        return this.#data.tags.get(key(tagNameOf(htmlNode)));
    }

    public getGlobalTags(): Iterable<HtmlTag> {
        return this.#data.tags.values();
    }

    #extensions(): HtmlTag[] {
        const extension = this.#subclassExtensions.get("HTMLElement");

        return extension ? [extension] : [];
    }

    #cached<T>(
        cache: Map<string, ReadonlyMap<string, T>>,
        tagName: string,
        build: () => ReadonlyMap<string, T>,
    ) {
        let result = cache.get(tagName);

        if (!result) {
            result = build();
            cache.set(tagName, result);
        }

        return result;
    }

    public getAllAttributesForTag(htmlNode: HtmlNode | string): ReadonlyMap<string, HtmlAttr> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.attrs, tagName, () =>
            mergeRelatedMembers(this.#iterateMembers(tagName, "attributes")),
        );
    }

    public getAllPropertiesForTag(htmlNode: HtmlNode | string): ReadonlyMap<string, HtmlProp> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.props, tagName, () =>
            mergeRelatedMembers(this.#iterateMembers(tagName, "properties")),
        );
    }

    public getAllEventsForTag(htmlNode: HtmlNode | string): ReadonlyMap<string, HtmlEvent> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.events, tagName, () =>
            mergeRelatedEvents(this.#iterateEvents(tagName)),
        );
    }

    public getAllSlotsForTag(htmlNode: HtmlNode | string): ReadonlyMap<string, HtmlSlot> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.slots, tagName, () =>
            mergeNamedRelated(this.#iterateMembers(tagName, "slots")),
        );
    }

    public getAllCssPartsForTag(htmlNode: HtmlNode | string): ReadonlyMap<string, HtmlCssPart> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.cssParts, tagName, () =>
            mergeNamedRelated(this.#iterateCss(tagName, "cssParts")),
        );
    }

    public getAllCssPropertiesForTag(
        htmlNode: HtmlNode | string,
    ): ReadonlyMap<string, HtmlCssProperty> {
        const tagName = tagNameOf(htmlNode);

        return this.#cached(this.#related.cssProperties, tagName, () =>
            mergeNamedRelated(this.#iterateCss(tagName, "cssProperties")),
        );
    }

    public getHtmlAttrTarget(htmlNodeAttr: IHtmlNodeAttrProp): HtmlProp | undefined;
    public getHtmlAttrTarget(
        htmlNodeAttr: IHtmlNodeAttr | IHtmlNodeBooleanAttribute,
    ): HtmlAttr | undefined;
    public getHtmlAttrTarget(htmlNodeAttr: IHtmlNodeAttrEventListener): HtmlEvent | undefined;
    public getHtmlAttrTarget(htmlNodeAttr: HtmlNodeAttr): HtmlAttrTarget | undefined;
    public getHtmlAttrTarget(htmlNodeAttr: HtmlNodeAttr): HtmlAttrTarget | undefined {
        const name = key(htmlNodeAttr.name);
        const tag = htmlNodeAttr.htmlNode;

        switch (htmlNodeAttr.kind) {
            case HtmlNodeAttrKind.EVENT_LISTENER:
                return this.getAllEventsForTag(tag).get(name);
            case HtmlNodeAttrKind.BOOLEAN_ATTRIBUTE:
            case HtmlNodeAttrKind.ATTRIBUTE:
                return this.getAllAttributesForTag(tag).get(name);
            case HtmlNodeAttrKind.PROPERTY:
                return this.getAllPropertiesForTag(tag).get(name);
        }
    }

    *#iterateMembers<K extends "attributes" | "properties" | "slots">(
        tagName: string,
        feature: K,
    ): Generator<HtmlTag[K][number]> {
        const htmlTag = this.getHtmlTag(tagName);

        if (htmlTag) yield* htmlTag[feature];

        for (const extension of this.#extensions()) yield* extension[feature];

        yield* this.#data.global[feature].values() as Iterable<HtmlTag[K][number]>;
    }

    *#iterateCss<K extends "cssParts" | "cssProperties">(
        tagName: string,
        feature: K,
    ): Generator<HtmlTag[K][number]> {
        if (tagName === "") {
            for (const tag of this.#data.tags.values()) yield* tag[feature];
        } else {
            const htmlTag = this.getHtmlTag(tagName);

            if (htmlTag) yield* htmlTag[feature];
        }

        for (const extension of this.#extensions()) yield* extension[feature];

        yield* this.#data.global[feature].values() as Iterable<HtmlTag[K][number]>;
    }

    /**
     * Events bubble, so events of every other tag are valid too.
     */
    *#iterateEvents(tagName: string): Generator<HtmlEvent> {
        const htmlTag = this.getHtmlTag(tagName);

        if (htmlTag) yield* htmlTag.events;

        for (const extension of this.#extensions()) yield* extension.events;

        const own = new Set(htmlTag?.events.map((event) => event.name));

        for (const tag of this.#data.tags.values()) {
            if (tag.tagName === tagName) continue;

            for (const event of tag.events) if (!own.has(event.name)) yield event;
        }

        for (const event of this.#data.global.events.values()) {
            if (!own.has(event.name)) yield event;
        }
    }
}

function mergeRelatedType(a: BindingType, b: BindingType): BindingType {
    return { kind: "union", types: [a, b] };
}

function mergeRelatedMembers<T extends HtmlMember>(members: Iterable<T>): ReadonlyMap<string, T> {
    const merged = new Map<string, T>();

    for (const member of members) {
        const name = key(member.name);
        const existing = merged.get(name);

        if (!existing) {
            merged.set(name, member);
            continue;
        }

        const previous = existing.getType;
        let type: BindingType | undefined;

        merged.set(name, {
            ...existing,
            description: undefined,
            required: existing.required && member.required,
            builtIn: existing.required && member.required,
            fromTagName: existing.fromTagName || member.fromTagName,
            getType: () => (type ??= mergeRelatedType(previous(), member.getType())),
            related: existing.related ? [...existing.related, member] : [existing, member],
        });
    }

    return merged;
}

function mergeRelatedEvents(events: Iterable<HtmlEvent>): ReadonlyMap<string, HtmlEvent> {
    const merged = new Map<string, HtmlEvent>();

    for (const event of events) {
        const name = key(event.name);
        const existing = merged.get(name);

        if (!existing) {
            merged.set(name, event);
            continue;
        }

        const previous = existing.getType;
        let type: BindingType | undefined;

        merged.set(name, {
            ...existing,
            global: existing.global && event.global,
            description: undefined,
            getType: () => (type ??= mergeRelatedType(previous(), event.getType())),
            related: existing.related ? [...existing.related, event] : [existing, event],
            fromTagName: existing.fromTagName || event.fromTagName,
        });
    }

    return merged;
}

function mergeNamedRelated<T extends { name: string; related?: T[] }>(
    items: Iterable<T>,
): ReadonlyMap<string, T> {
    const merged = new Map<string, T>();

    for (const item of items) {
        const name = key(item.name);
        const existing = merged.get(name);

        merged.set(
            name,
            existing
                ? {
                      ...item,
                      related: existing.related ? [...existing.related, item] : [existing, item],
                  }
                : item,
        );
    }

    return merged;
}
