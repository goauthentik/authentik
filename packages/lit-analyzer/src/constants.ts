/**
 * @file Lit template syntax constants.
 */

export type LitHtmlAttributeModifier = "." | "?" | "@";

export const LIT_HTML_PROP_ATTRIBUTE_MODIFIER = ".";
export const LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER = "?";
export const LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER = "@";

export const LIT_HTML_ATTRIBUTE_MODIFIERS: readonly LitHtmlAttributeModifier[] = [
    LIT_HTML_PROP_ATTRIBUTE_MODIFIER,
    LIT_HTML_BOOLEAN_ATTRIBUTE_MODIFIER,
    LIT_HTML_EVENT_LISTENER_ATTRIBUTE_MODIFIER,
];

export const TS_IGNORE_FLAG = "@ts-ignore";
