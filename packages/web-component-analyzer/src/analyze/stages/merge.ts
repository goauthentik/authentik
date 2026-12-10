/**
 * @file Merging features found by several flavors or declarations into one.
 */

import type {
    ComponentEvent,
    ComponentFeatures,
    ComponentMember,
    ComponentMemberAttribute,
    ComponentMemberProperty,
    ComponentMethod,
    JsDoc,
    ModifierKind,
    PriorityKind,
} from "#model";

function mergeNamedEntries<T>(
    entries: readonly T[],
    getName: (entry: T) => string,
    merge?: (left: T, right: T) => T,
): T[] {
    const merged = new Map<string, T>();

    for (const entry of entries) {
        const name = getName(entry);
        const existing = merged.get(name);

        if (existing === undefined) merged.set(name, entry);
        else if (merge) merged.set(name, merge(existing, entry));
    }

    return [...merged.values()];
}

function mergeJsDoc(left: JsDoc | undefined, right: JsDoc | undefined): JsDoc | undefined {
    if (!left) return right;
    if (!right) return left;

    return { ...left, description: left.description ?? right.description };
}

/**
 * Keep only modifiers both sides agree on.
 */
function mergeModifiers(
    left: Set<ModifierKind> | undefined,
    right: Set<ModifierKind> | undefined,
): Set<ModifierKind> | undefined {
    const merged = new Set<ModifierKind>();

    for (const modifier of ["static", "readonly"] as const) {
        if (left?.has(modifier) && right?.has(modifier)) merged.add(modifier);
    }

    return merged.size ? merged : undefined;
}

function mergeMethods(methods: readonly ComponentMethod[]): ComponentMethod[] {
    return mergeNamedEntries(
        methods,
        (method) => method.name,
        (left, right) => ({ ...left, jsDoc: mergeJsDoc(left.jsDoc, right.jsDoc) }),
    );
}

function mergeEvents(events: readonly ComponentEvent[]): ComponentEvent[] {
    return mergeNamedEntries(
        events,
        (event) => event.name,
        (left, right) => ({
            ...left,
            jsDoc: mergeJsDoc(left.jsDoc, right.jsDoc),
            type: () => left.type?.() ?? right.type?.() ?? { kind: "any" },
            typeHint: left.typeHint || right.typeHint,
        }),
    );
}

const PRIORITY: Record<PriorityKind, number> = { low: 0, medium: 1, high: 2 };

interface MergeMap {
    props: Map<string, ComponentMemberProperty>;
    attrs: Map<string, ComponentMemberAttribute>;
}

/**
 * Merge members by property and attribute name, highest priority first.
 */
export function mergeMembers(members: readonly ComponentMember[]): ComponentMember[] {
    // Array.prototype.sort is stable, so equal priorities keep discovery order.
    const sorted = members.toSorted(
        (a, b) => PRIORITY[b.priority ?? "low"] - PRIORITY[a.priority ?? "low"],
    );
    const map: MergeMap = { props: new Map(), attrs: new Map() };

    for (const member of sorted) {
        const mergeable = findMemberToMerge(member, map);
        let merged = member;

        if (mergeable) {
            removeFromMergeMap(mergeable, map);
            removeFromMergeMap(member, map);
            merged = mergeMemberIntoMember(mergeable, member);
        }

        if (merged.kind === "attribute") map.attrs.set(merged.attrName, merged);
        else map.props.set(merged.propName, merged);
    }

    return [...map.props.values(), ...map.attrs.values()].map((member) => ({
        ...member,
        priority: "high",
    }));
}

function removeFromMergeMap(member: ComponentMember, map: MergeMap): void {
    if (member.kind === "attribute") {
        map.attrs.delete(member.attrName);

        return;
    }

    map.props.delete(member.propName);
    if (member.attrName !== undefined) map.attrs.delete(member.attrName);
}

function findMemberToMerge(member: ComponentMember, map: MergeMap): ComponentMember | undefined {
    const { attrName, propName } = member;

    if (propName !== undefined) {
        const mergeable = map.props.get(propName) ?? map.attrs.get(propName);

        if (mergeable) return mergeable;
    }

    if (attrName === undefined) return undefined;

    const attribute = map.attrs.get(attrName);

    if (attribute) return attribute;

    // A property named like the attribute only merges if it has no other attribute.
    const property = map.props.get(attrName);

    if (property && property.attrName === undefined) return property;

    for (const candidate of map.props.values()) {
        if (candidate.attrName === attrName) return candidate;
    }

    return undefined;
}

/**
 * Merge two members, preferring the left one and properties over attributes.
 */
function mergeMemberIntoMember(left: ComponentMember, right: ComponentMember): ComponentMember {
    if (left.kind === "attribute" && right.kind === "property")
        return mergeMemberIntoMember(right, left);

    const type =
        left.kind === right.kind || left.kind === "property"
            ? (left.type ?? right.type)
            : (right.type ?? left.type);

    return {
        ...left,
        attrName: left.attrName ?? right.attrName,
        type,
        typeHint: left.typeHint ?? right.typeHint,
        jsDoc: mergeJsDoc(left.jsDoc, right.jsDoc),
        modifiers: mergeModifiers(left.modifiers, right.modifiers),
        meta: left.meta ?? right.meta,
        default: left.default === undefined ? right.default : left.default,
        required: left.required ?? right.required,
        visibility: left.visibility ?? right.visibility,
        deprecated: left.deprecated ?? right.deprecated,
        declaration: right.declaration ?? left.declaration,
    } as ComponentMember;
}

/**
 * Merge one or more feature collections into one, earlier entries winning.
 */
export function mergeFeatures(
    collections: ComponentFeatures | readonly ComponentFeatures[],
): ComponentFeatures {
    if (Array.isArray(collections)) {
        if (collections.length === 1) return collections[0]!;

        const list = collections as readonly ComponentFeatures[];

        return mergeFeatures({
            members: list.flatMap((c) => c.members),
            methods: list.flatMap((c) => c.methods),
            events: list.flatMap((c) => c.events),
            slots: list.flatMap((c) => c.slots),
            cssProperties: list.flatMap((c) => c.cssProperties),
            cssParts: list.flatMap((c) => c.cssParts),
        });
    }

    const collection = collections as ComponentFeatures;

    return {
        members: mergeMembers(collection.members),
        methods: mergeMethods(collection.methods),
        events: mergeEvents(collection.events),
        slots: mergeNamedEntries(collection.slots, (slot) => slot.name ?? ""),
        cssProperties: mergeNamedEntries(collection.cssProperties, (property) => property.name),
        cssParts: mergeNamedEntries(collection.cssParts, (part) => part.name),
    };
}
