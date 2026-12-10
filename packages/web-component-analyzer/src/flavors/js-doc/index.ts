/**
 * @file Components described with JSDoc tags (`@element`, `@prop`, `@fires`, `@slot`, ...).
 */

import type {
    AnalyzerContext,
    AnalyzerFlavor,
    DefinitionDiscovery,
    FeatureDiscoverMap,
} from "#analyze/context";
import { refineDeclaration, refineFeature } from "#flavors/js-doc/refine";
import type {
    ComponentCssPart,
    ComponentCssProperty,
    ComponentEvent,
    ComponentMember,
    ComponentSlot,
    HintType,
    JsDocTagParsed,
} from "#model";
import { isHintType } from "#model";
import { getNodeIdentifier, getNodeSourceFileLang } from "#util/ast";
import { lazyChecked } from "#util/checker";
import { getJsDoc } from "#util/js-doc";
import { parseJsDocTypeExpression } from "#util/type";

import type { JSDocTag, Node } from "typescript/ast";
import { isClassDeclaration, isInterfaceDeclaration } from "typescript/ast/is";

/**
 * Map the given JSDoc tags of a node, or `undefined` if it has none.
 */
function mapJsDocTags<T>(
    node: Node,
    tagNames: readonly string[],
    transform: (tagNode: JSDocTag | undefined, parsed: JsDocTagParsed) => T | undefined,
): T[] | undefined {
    const tags = getJsDoc(node, tagNames)?.tags;

    if (!tags?.length) return undefined;

    return tags.flatMap((tag) => transform(tag.node, tag.parsed()) ?? []);
}

const isComponentNode = (node: Node) => isInterfaceDeclaration(node) || isClassDeclaration(node);

const describe = (description: string | undefined) =>
    description === undefined ? undefined : { description };

function discoverDefinitions(node: Node): DefinitionDiscovery | undefined {
    if (!isComponentNode(node)) return undefined;

    const identifierNode = getNodeIdentifier(node);
    const definitions = mapJsDocTags(node, ["customelement", "element"], (tagNode, { name }) => ({
        tagName: name ?? "",
        identifierNode,
        tagNameNode: tagNode,
    }));

    return definitions && { definitions, descend: true };
}

function discoverCssParts(node: Node): ComponentCssPart[] | undefined {
    if (!isComponentNode(node)) return undefined;

    return mapJsDocTags(node, ["csspart"], (_, { name, description }) =>
        name ? { name, jsDoc: describe(description) } : undefined,
    );
}

function discoverCssProperties(node: Node): ComponentCssProperty[] | undefined {
    if (!isComponentNode(node)) return undefined;

    return mapJsDocTags(
        node,
        ["cssprop", "cssproperty", "cssvar", "cssvariable"],
        (_, { name, description, type, default: def }) =>
            name
                ? { name, jsDoc: describe(description), typeHint: type || undefined, default: def }
                : undefined,
    );
}

function discoverEvents(node: Node, context: AnalyzerContext): ComponentEvent[] | undefined {
    if (!isComponentNode(node)) return undefined;

    return mapJsDocTags(node, ["event", "fires", "emits"], (tagNode, { name, description, type }) =>
        name && tagNode
            ? {
                  name,
                  jsDoc: describe(description),
                  type:
                      type === undefined
                          ? undefined
                          : lazyChecked(context.checker, () =>
                                parseJsDocTypeExpression(type, context),
                            ),
                  typeHint: type,
                  node: tagNode,
              }
            : undefined,
    );
}

/**
 * Tag names permitted in a slot, from `@slot {"div"|"span"} name`.
 */
function getPermittedTagNames(
    type: string | undefined,
    context: AnalyzerContext,
): string[] | undefined {
    if (type === undefined) return undefined;

    const parsed = parseJsDocTypeExpression(type, context);

    if (!isHintType(parsed)) return undefined;

    const literals = (types: readonly HintType[]) =>
        types.flatMap((member) => (member.kind === "literal" ? [String(member.value)] : []));

    if (parsed.kind === "literal") return literals([parsed]);
    if (parsed.kind === "union") return literals(parsed.types);

    return undefined;
}

function discoverSlots(node: Node, context: AnalyzerContext): ComponentSlot[] | undefined {
    if (!isComponentNode(node)) return undefined;

    return mapJsDocTags(node, ["slot"], (_, { name, type, description }) => ({
        // `-` marks the unnamed slot.
        name: name === "-" ? undefined : name,
        jsDoc: describe(description),
        permittedTagNames: getPermittedTagNames(type, context),
    }));
}

function discoverMembers(node: Node, context: AnalyzerContext): ComponentMember[] | undefined {
    if (!isComponentNode(node)) return undefined;

    const priority = getNodeSourceFileLang(node) === "js" ? "high" : "medium";
    const typeOf = (type: string | undefined) =>
        lazyChecked(context.checker, () =>
            type ? parseJsDocTypeExpression(type, context) : { kind: "any" as const },
        );

    const properties = mapJsDocTags(
        node,
        ["prop", "property"],
        (tagNode, { name, default: def, type, description }): ComponentMember | undefined =>
            name
                ? {
                      priority,
                      kind: "property",
                      propName: name,
                      jsDoc: describe(description),
                      typeHint: type,
                      type: typeOf(type),
                      node: tagNode ?? node,
                      default: def,
                  }
                : undefined,
    );

    const attributes = mapJsDocTags(
        node,
        ["attr", "attribute"],
        (tagNode, { name, default: def, type, description }): ComponentMember | undefined =>
            name
                ? {
                      priority,
                      kind: "attribute",
                      attrName: name,
                      jsDoc: describe(description),
                      typeHint: type,
                      type: typeOf(type),
                      node: tagNode ?? node,
                      default: def,
                  }
                : undefined,
    );

    if (!attributes && !properties) return undefined;

    return [...(attributes ?? []), ...(properties ?? [])];
}

const discoverFeatures: FeatureDiscoverMap<AnalyzerContext> = {
    csspart: discoverCssParts,
    cssproperty: discoverCssProperties,
    event: discoverEvents,
    slot: discoverSlots,
    member: discoverMembers,
};

const onHTMLElement =
    <T>(discover: (node: Node, context: AnalyzerContext) => T[] | undefined) =>
    (node: Node, context: AnalyzerContext): T[] | undefined =>
        isInterfaceDeclaration(node) && node.name.text === "HTMLElement"
            ? discover(node, context)
            : undefined;

export const jsDocFlavor: AnalyzerFlavor = {
    name: "js-doc",
    discoverDefinitions,
    discoverFeatures,
    // Tags on `interface HTMLElement` apply to every element.
    discoverGlobalFeatures: {
        csspart: onHTMLElement(discoverCssParts),
        cssproperty: onHTMLElement(discoverCssProperties),
        event: onHTMLElement(discoverEvents),
        slot: onHTMLElement(discoverSlots),
        member: onHTMLElement(discoverMembers),
    },
    refineFeature,
    refineDeclaration,
};
