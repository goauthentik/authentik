/**
 * @file Han Script utilities
 */

import { UnwrapSet } from "#common/sets";
import { TargetLanguageTag } from "#common/ui/locale/definitions";

import {
    HanScriptTag,
    resolveChineseScript,
    resolveChineseScriptLegacy,
    ZHRegionToHanScript,
} from "@goauthentik/core/locale";

export { HanScriptTag, resolveChineseScript, resolveChineseScriptLegacy, ZHRegionToHanScript };

//#region Constants

/**
 * An enum-like record of language tag constants that require special handling.
 */
export const CJKLanguageTag = {
    HanSimplified: "zh-Hans",
    HanTraditional: "zh-Hant",
    Japanese: "ja-JP",
    Korean: "ko-KR",
} as const satisfies Record<string, TargetLanguageTag>;

export type CJKLanguageTag = (typeof CJKLanguageTag)[keyof typeof CJKLanguageTag];

/**
 * A set of **supported language tags** representing languages using Han scripts, i.e. Chinese.
 */
export const HanLanguageTags = new Set([
    CJKLanguageTag.HanSimplified,
    CJKLanguageTag.HanTraditional,
] as const satisfies TargetLanguageTag[]);

export type HanLanguageTag = UnwrapSet<typeof HanLanguageTags>;

/**
 * A set of **supported language tags** representing Chinese, Japanese, and Korean languages.
 */
export const CJKLanguageTags = new Set<CJKLanguageTag>(Object.values(CJKLanguageTag));

//#endregion

/**
 * Resolve Chinese locale fallback to either zh-Hans or zh-Hant.
 */
export function resolveChineseFallback(
    candidate: string,
): typeof CJKLanguageTag.HanSimplified | typeof CJKLanguageTag.HanTraditional {
    const script = resolveChineseScriptLegacy(candidate);

    return script === HanScriptTag.Traditional
        ? CJKLanguageTag.HanTraditional
        : CJKLanguageTag.HanSimplified;
}

//#region Type Guards

export function isCJKLanguageTag(languageTag: string): languageTag is CJKLanguageTag {
    return CJKLanguageTags.has(languageTag as CJKLanguageTag);
}

export function isHanLanguageTag(languageTag: string): languageTag is HanLanguageTag {
    return HanLanguageTags.has(languageTag as HanLanguageTag);
}

//#endregion
