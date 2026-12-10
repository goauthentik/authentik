/**
 * @file Splits a Lit binding name into its modifier and name.
 */

import type { LitHtmlAttributeModifier } from "#constants";

export function parseLitAttrName(attributeName: string): {
    name: string;
    modifier?: LitHtmlAttributeModifier;
} {
    const [, modifier, name = ""] = /^([.?@])?(.*)/s.exec(attributeName) ?? [];

    return { name, modifier: modifier as LitHtmlAttributeModifier | undefined };
}
