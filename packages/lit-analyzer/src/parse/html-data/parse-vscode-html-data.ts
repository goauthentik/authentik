/**
 * @file Converts VS Code custom HTML data into an {@linkcode HtmlDataCollection}.
 */

import type { HtmlAttr, HtmlDataCollection, HtmlEvent, HtmlTag } from "#parse/html-data/html-tag";

import type { HintType } from "@goauthentik/web-component-analyzer";

import type {
    HTMLDataV1,
    IAttributeData,
    ITagData,
    IValueData,
    IValueSet,
    MarkupContent,
} from "vscode-html-languageservice";

export interface ParseVscodeHtmlDataConfig {
    builtIn?: boolean;
    typeMap?: ReadonlyMap<string, HintType>;
}

const ANY: HintType = { kind: "any" };

export function parseVscodeHtmlData(
    data: HTMLDataV1,
    config: ParseVscodeHtmlDataConfig = {},
): HtmlDataCollection {
    const typeMap = new Map(valueSetsToTypeMap(data.valueSets ?? []));

    typeMap.set("v", { kind: "boolean" });

    for (const [name, type] of config.typeMap ?? []) {
        typeMap.set(name, type);
    }

    const resolved: ParseVscodeHtmlDataConfig = { ...config, typeMap };
    const globalAttributes = (data.globalAttributes ?? []).map((attr) =>
        tagDataToHtmlTagAttr(attr, resolved),
    );

    return {
        tags: (data.tags ?? []).map((tag) => tagDataToHtmlTag(tag, resolved)),
        global: {
            attributes: globalAttributes,
            events: attrsToEvents(globalAttributes).map((event) => ({ ...event, global: true })),
        },
    };
}

function tagDataToHtmlTag(tagData: ITagData, config: ParseVscodeHtmlDataConfig): HtmlTag {
    const attributes = tagData.attributes.map((attr) =>
        tagDataToHtmlTagAttr(attr, config, tagData.name),
    );

    return {
        tagName: tagData.name,
        description: markupToString(tagData.description),
        attributes,
        events: attrsToEvents(attributes),
        properties: [],
        slots: [],
        builtIn: config.builtIn,
        cssParts: [],
        cssProperties: [],
    };
}

function tagDataToHtmlTagAttr(
    attr: IAttributeData,
    config: ParseVscodeHtmlDataConfig,
    fromTagName?: string,
): HtmlAttr {
    const { name, description, valueSet, values } = attr;
    const type =
        valueSet !== undefined
            ? config.typeMap?.get(valueSet)
            : values !== undefined
              ? attrValuesToUnion(values)
              : undefined;

    return {
        kind: "attribute",
        name,
        description: markupToString(description),
        fromTagName,
        getType: () => type ?? ANY,
        builtIn: config.builtIn,
    };
}

function valueSetsToTypeMap(valueSets: readonly IValueSet[]): Map<string, HintType> {
    return new Map(valueSets.map((set) => [set.name, attrValuesToUnion(set.values)]));
}

function attrValuesToUnion(values: readonly IValueData[]): HintType {
    return {
        kind: "union",
        types: values.map((value) => ({ kind: "literal", value: value.name })),
    };
}

function markupToString(value: string | MarkupContent | undefined): string | undefined {
    return value === undefined || typeof value === "string" ? value : value.value;
}

function attrsToEvents(attrs: readonly HtmlAttr[]): HtmlEvent[] {
    return attrs
        .filter((attr) => attr.name.startsWith("on"))
        .map((attr) => ({
            name: attr.name.slice(2),
            description: attr.description,
            fromTagName: attr.fromTagName,
            getType: () => ANY,
            builtIn: attr.builtIn,
        }));
}
