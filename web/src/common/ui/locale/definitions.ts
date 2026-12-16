import { allLocales, sourceLocale as SourceLanguageTag } from "../../../locale-codes.js";

export type TargetLanguageTag = (typeof allLocales)[number];
export const TargetLanguageTags = new Set<TargetLanguageTag>(allLocales);

/**
 * The language tag representing the pseudo-locale for testing.
 */
const PseudoLanguageTag = "en-XA" as const satisfies TargetLanguageTag;

export { PseudoLanguageTag, SourceLanguageTag };
