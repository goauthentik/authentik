import { SourceLanguageTag, type TargetLanguageTag } from "#common/ui/locale/definitions";

/**
 * URLs of a page's compiled JSON envelopes, keyed by language tag.
 */
export type LocalizedDocument = { readonly [SourceLanguageTag]: string } & {
    readonly [Tag in TargetLanguageTag]?: string;
};

/**
 * Pick the envelope URL for a language tag.
 *
 * @remarks
 *   Prefers an exact match, then another region of the same language (`ja`
 *   for `ja-JP`), then the source locale.
 */
export function resolveLocalizedDocument(document: LocalizedDocument, languageTag: string): string {
    const exact = document[languageTag as TargetLanguageTag];

    if (exact) return exact;

    const [language] = languageTag.split("-");

    for (const [tag, url] of Object.entries(document)) {
        if (url && tag.split("-")[0] === language) return url;
    }

    return document[SourceLanguageTag];
}
