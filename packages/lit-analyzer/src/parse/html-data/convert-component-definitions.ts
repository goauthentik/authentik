/**
 * @file Converts web-component-analyzer results into HTML data.
 */

import type { HtmlDataCollection, HtmlDataFeatures, HtmlTag } from "#parse/html-data/html-tag";

import type {
    AnalyzerResult,
    ComponentDeclaration,
    ComponentDefinition,
    ComponentFeatures,
    HintType,
    MemberType,
} from "@goauthentik/web-component-analyzer";

export interface AnalyzeResultConversionOptions {
    /**
     * Expose properties without an attribute as attributes too. Used for
     * library declaration files, where attribute names are rarely declared.
     */
    addDeclarationPropertiesAsAttributes?: boolean;
}

const ANY: HintType = { kind: "any" };
const STRING: HintType = { kind: "string" };

/**
 * Not memoized: the analyzer's thunks memoize per checker, and tags outlive checkers.
 */
function lazyType(read: (() => MemberType) | undefined): () => MemberType {
    return () => read?.() ?? ANY;
}

export function convertAnalyzeResultToHtmlCollection(
    result: AnalyzerResult,
    options: AnalyzeResultConversionOptions = {},
): HtmlDataCollection {
    return {
        tags: result.componentDefinitions.map((definition) =>
            convertComponentDeclarationToHtmlTag(definition.declaration, definition, options),
        ),
        global: result.globalFeatures ? convertComponentFeaturesToHtml(result.globalFeatures) : {},
    };
}

export function convertComponentDeclarationToHtmlTag(
    declaration: ComponentDeclaration | undefined,
    definition: ComponentDefinition | undefined,
    { addDeclarationPropertiesAsAttributes }: AnalyzeResultConversionOptions = {},
): HtmlTag {
    const tagName = definition?.tagName ?? "";
    const builtIn =
        !definition ||
        (declaration?.sourceFile ?? definition.sourceFile).fileName.endsWith("lib.dom.d.ts");

    if (!declaration) {
        return {
            tagName,
            builtIn,
            attributes: [],
            events: [],
            properties: [],
            slots: [],
            cssParts: [],
            cssProperties: [],
        };
    }

    const htmlTag: HtmlTag = {
        declaration,
        tagName,
        builtIn,
        description: declaration.jsDoc?.description,
        ...convertComponentFeaturesToHtml(declaration, { builtIn, fromTagName: tagName }),
    };

    if (addDeclarationPropertiesAsAttributes && !builtIn) {
        for (const prop of htmlTag.properties) {
            const member = prop.declaration;

            if (
                member?.kind === "property" &&
                member.attrName === undefined &&
                member.node.getSourceFile().isDeclarationFile
            ) {
                htmlTag.attributes.push({ ...prop, kind: "attribute" });
            }
        }
    }

    return htmlTag;
}

export function convertComponentFeaturesToHtml(
    features: ComponentFeatures,
    { builtIn, fromTagName }: { builtIn?: boolean; fromTagName?: string } = {},
): HtmlDataFeatures {
    const result: HtmlDataFeatures = {
        attributes: [],
        events: [],
        properties: [],
        slots: [],
        cssParts: [],
        cssProperties: [],
    };

    for (const event of features.events) {
        result.events.push({
            declaration: event,
            description: event.jsDoc?.description,
            name: event.name,
            getType: lazyType(event.type),
            fromTagName,
            builtIn,
        });

        result.attributes.push({
            kind: "attribute",
            name: `on${event.name}`,
            description: event.jsDoc?.description,
            getType: () => STRING,
            declaration: {
                kind: "attribute",
                attrName: `on${event.name}`,
                jsDoc: event.jsDoc,
                node: event.node,
                type: () => ANY,
            },
            builtIn,
            fromTagName,
        });
    }

    for (const cssPart of features.cssParts) {
        result.cssParts.push({
            declaration: cssPart,
            description: cssPart.jsDoc?.description,
            name: cssPart.name || "",
            fromTagName,
        });
    }

    for (const cssProperty of features.cssProperties) {
        result.cssProperties.push({
            declaration: cssProperty,
            description: cssProperty.jsDoc?.description,
            name: cssProperty.name || "",
            typeHint: cssProperty.typeHint,
            fromTagName,
        });
    }

    for (const slot of features.slots) {
        result.slots.push({
            declaration: slot,
            description: slot.jsDoc?.description,
            name: slot.name || "",
            fromTagName,
        });
    }

    for (const member of features.members) {
        if (member.visibility !== undefined && member.visibility !== "public") continue;
        if (member.modifiers?.has("static") || member.modifiers?.has("readonly")) continue;

        const base = {
            declaration: member,
            description: member.jsDoc?.description,
            getType: lazyType(member.type),
            builtIn,
            fromTagName,
            required: member.required,
        };

        if (member.kind === "property") {
            result.properties.push({ ...base, kind: "property", name: member.propName });
        }

        if (member.attrName !== undefined) {
            result.attributes.push({ ...base, kind: "attribute", name: member.attrName });
        }
    }

    return result;
}
