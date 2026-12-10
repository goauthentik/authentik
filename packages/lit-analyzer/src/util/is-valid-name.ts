/**
 * @file Attribute and custom element name validation.
 */

/**
 * Characters illegal in attribute names, per the HTML syntax spec.
 */
const ILLEGAL_CHARACTERS = /[ "'>/=]/;

/**
 * Unicode noncharacters, per the Infra spec.
 */
const NONCHARACTERS = /[￿￾﷐-﷯]/;

function hasOnlyValidCharacters(name: string): boolean {
    return !ILLEGAL_CHARACTERS.test(name) && !NONCHARACTERS.test(name);
}

export function isValidAttributeName(input: string): boolean {
    return hasOnlyValidCharacters(input);
}

export function isValidCustomElementName(input: string): boolean {
    return input.includes("-") && input.toLowerCase() === input && hasOnlyValidCharacters(input);
}

export function isCustomElementTagName(tagName: string): boolean {
    return tagName.includes("-");
}
