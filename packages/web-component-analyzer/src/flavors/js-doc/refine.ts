/**
 * @file Refining features and declarations from JSDoc tags on them.
 */

import type { AnalyzerContext, FeatureRefineMap } from "#analyze/context";
import type {
    ComponentDeclaration,
    ComponentMember,
    ComponentMemberReflectKind,
    JsDoc,
    ModifierKind,
    VisibilityKind,
} from "#model";
import { lazyChecked } from "#util/checker";
import { parseJsDocTypeExpression } from "#util/type";

type Refinable = Partial<
    Pick<
        ComponentMember,
        | "deprecated"
        | "visibility"
        | "required"
        | "default"
        | "reflect"
        | "type"
        | "typeHint"
        | "modifiers"
    > & { propName: string; attrName: string }
>;

type Apply = <T extends Refinable>(feature: T, jsDoc: JsDoc, context: AnalyzerContext) => T;

const findTag = (jsDoc: JsDoc, ...names: string[]) =>
    jsDoc.tags?.find((tag) => names.includes(tag.tag));

const applyDeprecated: Apply = (feature, jsDoc) => {
    const tag = findTag(jsDoc, "deprecated");

    return tag ? { ...feature, deprecated: tag.comment || true } : feature;
};

const VISIBILITY: Record<string, VisibilityKind | undefined> = {
    public: "public",
    protected: "protected",
    private: "private",
    package: "private",
};

const applyVisibility: Apply = (feature, jsDoc) => {
    const tag = findTag(jsDoc, "public", "protected", "private", "package", "access");

    if (!tag) return feature;

    const key = tag.tag === "access" ? tag.parsed().name : tag.tag;

    return { ...feature, visibility: key === undefined ? undefined : VISIBILITY[key] };
};

const applyRequired: Apply = (feature, jsDoc) => {
    const tag = findTag(jsDoc, "optional", "required");

    return tag ? { ...feature, required: tag.tag === "required" } : feature;
};

const applyDefault: Apply = (feature, jsDoc) => {
    const tag = findTag(jsDoc, "default");

    return tag ? { ...feature, default: tag.comment } : feature;
};

const REFLECT = new Set<string>(["to-attribute", "to-property", "both"]);

const applyReflect: Apply = (feature, jsDoc) => {
    const tag = findTag(jsDoc, "reflect");

    if (!tag || feature.reflect !== undefined) return feature;

    const reflect =
        tag.comment && REFLECT.has(tag.comment)
            ? (tag.comment as ComponentMemberReflectKind)
            : undefined;

    return { ...feature, reflect };
};

const applyType: Apply = (feature, jsDoc, context) => {
    const type = findTag(jsDoc, "type")?.parsed().type;

    if (!type || feature.typeHint !== undefined) return feature;

    return {
        ...feature,
        typeHint: type,
        type:
            feature.type ??
            lazyChecked(context.checker, () => parseJsDocTypeExpression(type, context)),
    };
};

const applyAttribute: Apply = (feature, jsDoc, context) => {
    const tag = findTag(jsDoc, "attr", "attribute");

    if (!tag || feature.attrName !== undefined) return feature;

    const parsed = tag.parsed();
    const result = {
        ...feature,
        attrName: parsed.name || feature.propName,
        default: feature.default ?? parsed.default,
    };

    // `@attr {type}` also types the attribute.
    if (parsed.type !== undefined && result.typeHint === undefined) {
        const type = parsed.type;

        result.typeHint = type;
        result.type =
            feature.type ??
            lazyChecked(context.checker, () => parseJsDocTypeExpression(type, context));
    }

    return result;
};

const applyModifiers: Apply = (feature, jsDoc) => {
    if (!findTag(jsDoc, "readonly")) return feature;

    return { ...feature, modifiers: new Set<ModifierKind>(feature.modifiers).add("readonly") };
};

const hasIgnoreTag = (jsDoc: JsDoc) => !!findTag(jsDoc, "ignore");

function refineWith<T extends Refinable & { jsDoc?: JsDoc }>(
    feature: T,
    context: AnalyzerContext,
    steps: readonly Apply[],
): T | undefined {
    const jsDoc = feature.jsDoc;

    if (!jsDoc?.tags) return feature;
    if (hasIgnoreTag(jsDoc)) return undefined;

    return steps.reduce((current, apply) => apply(current, jsDoc, context), feature);
}

export const refineFeature: FeatureRefineMap = {
    event: (event, context) =>
        refineWith(event, context, [applyDeprecated, applyVisibility, applyType]),
    method: (method, context) => refineWith(method, context, [applyDeprecated, applyVisibility]),
    member: (member, context) =>
        refineWith(member, context, [
            applyDeprecated,
            applyVisibility,
            applyRequired,
            applyDefault,
            applyReflect,
            applyType,
            applyAttribute,
            applyModifiers,
        ]),
};

/**
 * Apply `@deprecated` on the declaration.
 */
export function refineDeclaration(
    declaration: ComponentDeclaration,
): ComponentDeclaration | undefined {
    const tag = declaration.jsDoc && findTag(declaration.jsDoc, "deprecated");

    return tag ? { ...declaration, deprecated: tag.comment || true } : undefined;
}
