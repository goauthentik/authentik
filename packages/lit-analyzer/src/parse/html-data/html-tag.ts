/**
 * @file The HTML data model: tags, members, events, slots and CSS hooks.
 */

import {
    LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER,
    LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
    LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
} from "#constants";
import { type BindingType, isCheckerType, typeToString } from "#typing/assignability";

import type {
    ComponentCssPart,
    ComponentCssProperty,
    ComponentDeclaration,
    ComponentEvent,
    ComponentMember,
    ComponentSlot,
    HintType,
} from "@goauthentik/web-component-analyzer";

import { TypeFlags, type Checker, type Type } from "typescript/sync";

export interface HtmlDataFeatures {
    attributes: HtmlAttr[];
    properties: HtmlProp[];
    events: HtmlEvent[];
    slots: HtmlSlot[];
    cssParts: HtmlCssPart[];
    cssProperties: HtmlCssProperty[];
}

export interface HtmlDataCollection {
    tags: HtmlTag[];
    global: Partial<HtmlDataFeatures>;
}

export interface NamedHtmlDataCollection {
    tags: string[];
    global: Partial<Record<keyof HtmlDataFeatures, string[]>>;
}

export interface HtmlTag extends HtmlDataFeatures {
    tagName: string;
    description?: string;
    builtIn?: boolean;
    global?: boolean;
    declaration?: ComponentDeclaration;
}

export type HtmlTagMemberKind = "attribute" | "property";

export interface HtmlMemberBase {
    kind: HtmlTagMemberKind;
    builtIn?: boolean;
    required?: boolean;
    description?: string;
    name?: string;
    fromTagName?: string;
    related?: HtmlMember[];
    declaration?: ComponentMember;
    getType(): BindingType;
}

export interface HtmlAttr extends HtmlMemberBase {
    kind: "attribute";
    name: string;
}

export interface HtmlProp extends HtmlMemberBase {
    kind: "property";
    name: string;
}

export type HtmlMember = HtmlAttr | HtmlProp;

export interface HtmlEvent {
    name: string;
    description?: string;
    builtIn?: boolean;
    global?: boolean;
    fromTagName?: string;
    related?: HtmlEvent[];
    declaration?: ComponentEvent;
    getType(): BindingType;
}

export interface HtmlSlot {
    name: string;
    fromTagName?: string;
    description?: string;
    related?: HtmlSlot[];
    declaration?: ComponentSlot;
}

export interface HtmlCssPart {
    name: string;
    fromTagName?: string;
    description?: string;
    related?: HtmlCssPart[];
    declaration?: ComponentCssPart;
}

export interface HtmlCssProperty {
    name: string;
    fromTagName?: string;
    description?: string;
    typeHint?: string;
    related?: HtmlCssProperty[];
    declaration?: ComponentCssProperty;
}

export type HtmlAttrTarget = HtmlEvent | HtmlMember;

export function isHtmlMember(target: HtmlAttrTarget): target is HtmlMember {
    return "kind" in target;
}

export function isHtmlAttr(target: HtmlAttrTarget): target is HtmlAttr {
    return isHtmlMember(target) && target.kind === "attribute";
}

export function isHtmlProp(target: HtmlAttrTarget): target is HtmlProp {
    return isHtmlMember(target) && target.kind === "property";
}

export function isHtmlEvent(target: HtmlAttrTarget): target is HtmlEvent {
    return !isHtmlMember(target);
}

export function litAttributeModifierForTarget(target: HtmlAttrTarget): string {
    if (isHtmlAttr(target)) {
        return isBooleanOnly(target.getType()) ? LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER : "";
    }

    if (isHtmlProp(target)) return LIT_HTML_PROP_ATTRIBUTE_MODIFIER;

    return LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER;
}

function isBooleanOnly(type: BindingType): boolean {
    if (isCheckerType(type)) {
        const members: readonly Type[] = type.isUnionType() ? type.getTypes() : [type];

        return members.every((member) => (member.flags & TypeFlags.BooleanLike) !== 0);
    }

    if (type.kind === "union") return type.types.length > 0 && type.types.every(isBooleanOnly);

    return type.kind === "boolean" || (type.kind === "literal" && typeof type.value === "boolean");
}

function isAnyHint(type: BindingType): boolean {
    return !isCheckerType(type) && (type as HintType).kind === "any";
}

export interface DescriptionOptions {
    markdown?: boolean;
}

function descriptionHeader(
    title: string,
    titleLevel: number,
    { markdown }: DescriptionOptions,
): string {
    if (!markdown) return title;

    return titleLevel === 0 ? `**${title.trim()}**` : `${"#".repeat(titleLevel)} ${title}`;
}

function descriptionListItem(item: string, { markdown }: DescriptionOptions): string {
    return markdown ? ` * ${item.replace("\n", " ")}` : ` * ${item}`;
}

function descriptionList<T>(
    title: string,
    items: readonly T[],
    toString: (item: T) => string,
    options: DescriptionOptions,
): string {
    const itemsDesc = items.map((item) => descriptionListItem(toString(item), options)).join("\n");

    return `${descriptionHeader(`${title}:`, 0, options)}\n${itemsDesc}`;
}

function relatedText(target: HtmlCssPart | HtmlCssProperty): string | undefined {
    if (target.related?.length) {
        return `From multiple elements: ${target.related.map((p) => `<${p.fromTagName}>`).join(", ")}`;
    }

    return target.fromTagName ? `From: <${target.fromTagName}>` : undefined;
}

function joinDefined(parts: readonly (string | undefined)[]): string {
    return parts.filter((part): part is string => part !== undefined).join("\n\n");
}

export function documentationForCssPart(cssPart: HtmlCssPart): string | undefined {
    return joinDefined([cssPart.description, relatedText(cssPart)]);
}

export function documentationForCssProperty(cssProperty: HtmlCssProperty): string | undefined {
    return joinDefined([cssProperty.description, cssProperty.typeHint, relatedText(cssProperty)]);
}

export function documentationForHtmlTag(
    htmlTag: HtmlTag,
    options: DescriptionOptions = {},
): string | undefined {
    let desc = htmlTag.description ?? "";

    if (htmlTag.slots.length > 0) {
        const items = htmlTag.slots.toSorted((a, b) => a.name.localeCompare(b.name));
        const list = descriptionList(
            "Slots",
            items,
            (slot) =>
                `${descriptionHeader(`@slot ${slot.name}`, 0, options)}${slot.description ? ` - ${slot.description}` : ""}`,
            options,
        );

        desc += `\n\n${list}`;
    }

    if (htmlTag.events.length > 0) {
        const items = htmlTag.events.toSorted((a, b) => a.name.localeCompare(b.name));
        const list = descriptionList(
            "Events",
            items,
            (event) =>
                `${descriptionHeader(`@fires ${event.name}`, 0, options)}${event.description ? ` - ${event.description}` : ""}`,
            options,
        );

        desc += `\n\n${list}`;
    }

    return desc || undefined;
}

export function documentationForTarget(
    target: HtmlAttrTarget,
    options: DescriptionOptions & { modifier?: string; checker?: Checker } = {},
): string {
    const typeText = targetKindAndTypeText(target, options);
    const documentation = descriptionForTarget(target, options);

    return `${typeText}${documentation !== undefined ? ` \n\n${documentation}` : ""}`;
}

export function descriptionForTarget(
    target: HtmlAttrTarget,
    options: DescriptionOptions = {},
): string | undefined {
    const related: readonly HtmlAttrTarget[] | undefined = target.related;

    if (related && related.length > 1) {
        const lines = related.map(
            (t, i) =>
                `${i + 1}. ${t.fromTagName ? `<${t.fromTagName}>: ` : "(global): "}${t.description || "[no documentation]"}`,
        );

        return `${descriptionHeader("Multiple declarations (best match first):", 0, options)}\n${lines.join("\n")}`;
    }

    return target.description;
}

/**
 * Checker types are printed only when `checker` is given.
 */
export function targetKindAndTypeText(
    target: HtmlAttrTarget,
    options: { modifier?: string; checker?: Checker } = {},
): string {
    const prefix = `(${targetKindText(target)}) ${options.modifier ?? ""}${target.name}`;
    const type = target.getType();

    if (isAnyHint(type)) return prefix;
    if (options.checker) return `${prefix}: ${typeToString(options.checker, type)}`;
    if (isCheckerType(type)) return prefix;

    return `${prefix}: ${hintToString(type)}`;
}

function hintToString(type: BindingType): string {
    if (isCheckerType(type)) return "unknown";

    switch (type.kind) {
        case "literal":
            return typeof type.value === "string" ? JSON.stringify(type.value) : String(type.value);
        case "array":
            return `${hintToString(type.element)}[]`;
        case "union":
            return type.types.map(hintToString).join(" | ");
        default:
            return type.kind;
    }
}

export function targetKindText(target: HtmlAttrTarget): string {
    if (isHtmlMember(target)) return target.kind;

    return "event";
}

function mergeFirstUnique<T, U>(items: readonly T[], uniqueOn: (item: T) => U): T[] {
    const seen = new Set<U>();

    return items.filter((item) => {
        const identity = uniqueOn(item);

        if (seen.has(identity)) return false;

        seen.add(identity);

        return true;
    });
}

const byName = (item: { name: string }): string => item.name;

export function mergeHtmlAttrs(attrs: readonly HtmlAttr[]): HtmlAttr[] {
    return mergeFirstUnique(attrs, byName);
}

export function mergeHtmlProps(props: readonly HtmlProp[]): HtmlProp[] {
    return mergeFirstUnique(props, byName);
}

export function mergeHtmlEvents(events: readonly HtmlEvent[]): HtmlEvent[] {
    return mergeFirstUnique(events, byName);
}

export function mergeHtmlSlots(slots: readonly HtmlSlot[]): HtmlSlot[] {
    return mergeFirstUnique(slots, byName);
}

export function mergeCssParts(cssParts: readonly HtmlCssPart[]): HtmlCssPart[] {
    return mergeFirstUnique(cssParts, byName);
}

export function mergeCssProperties(cssProperties: readonly HtmlCssProperty[]): HtmlCssProperty[] {
    return mergeFirstUnique(cssProperties, byName);
}

/**
 * Merges tags by name; later tags win, missing fields fall back to earlier ones.
 */
export function mergeHtmlTags(tags: readonly HtmlTag[]): HtmlTag[] {
    const merged = new Map<string, HtmlTag>();

    for (const tag of tags) {
        const existing = merged.get(tag.tagName);

        if (!existing) {
            merged.set(tag.tagName, tag);
            continue;
        }

        merged.set(tag.tagName, {
            ...tag,
            builtIn: tag.builtIn || existing.builtIn,
            declaration: tag.declaration ?? existing.declaration,
            global: tag.global || existing.global,
            description: tag.description || existing.description,
            attributes: mergeHtmlAttrs([...tag.attributes, ...existing.attributes]),
            properties: mergeHtmlProps([...tag.properties, ...existing.properties]),
            events: mergeHtmlEvents([...tag.events, ...existing.events]),
            slots: mergeHtmlSlots([...tag.slots, ...existing.slots]),
        });
    }

    return Array.from(merged.values());
}
