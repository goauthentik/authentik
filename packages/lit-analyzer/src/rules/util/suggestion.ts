/**
 * @file Shared context for "unknown attribute/property/event" suggestions.
 */

import type { HtmlTag } from "#parse/html-data/html-tag";
import type { RuleModuleContext } from "#rules/rule";

export interface TagOrigin {
    builtIn: boolean;
    fromLibrary: boolean;
    hasDeclaration: boolean;
}

export function tagOrigin(htmlTag: HtmlTag, { definitionStore }: RuleModuleContext): TagOrigin {
    const definition = definitionStore.getDefinitionForTagName(htmlTag.tagName);

    return {
        builtIn: htmlTag.builtIn ?? false,
        fromLibrary: definition?.sourceFile.isDeclarationFile ?? false,
        hasDeclaration: htmlTag.declaration !== undefined,
    };
}
