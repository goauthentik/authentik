/**
 * @file Lit-html and Web Component lint rules, sourced from `eslint-plugin-lit` and
 *   `eslint-plugin-wc`.
 *   oxlint's JS-plugin host is ESLint v9-compatible, so it loads these ESLint plugins directly via
 *   `jsPlugins` — authentik consumes them unmodified rather than re-implementing the rules. The
 *   enabled set mirrors each plugin's `flat/recommended` config, which is the exact set the former
 *   `@goauthentik/eslint-config` applied.
 */

/** A `jsPlugins` entry aliasing an ESLint plugin so its rules resolve under a short namespace. */
export interface JsPluginAlias {
    name: string;
    specifier: string;
}

/**
 * `jsPlugins` entries that load the ESLint web-component plugins. Aliased to `wc`/`lit` so the rule
 * names match each plugin's published rule namespace.
 */
export const WebComponentJsPlugins: JsPluginAlias[] = [
    { name: "wc", specifier: "eslint-plugin-wc" },
    { name: "lit", specifier: "eslint-plugin-lit" },
];

/**
 * Import patterns forbidden in Lit projects. Importing directly from Lit's internal subpackages
 * (`lit-html`, `lit-element`, `@lit/reactive-element`) can cause bundlers like Vite to load a
 * second Lit instance at runtime and makes imports inconsistent across the codebase.
 */
export const LitRestrictedImportPatterns = [
    {
        group: ["lit-html", "lit-html/**"],
        message:
            'Import from "lit", "lit/directives/*", "lit/directive.js", "lit/async-directive.js", or "lit/static-html.js" instead of "lit-html".',
    },
    {
        group: ["lit-element", "lit-element/**"],
        message: 'Import from "lit" instead of "lit-element".',
    },
    {
        group: ["@lit/reactive-element", "@lit/reactive-element/**"],
        message: 'Import from "lit" or "lit/decorators.js" instead of "@lit/reactive-element".',
    },
    {
        group: ["lit/decorators/**"],
        message: 'Import decorators from "lit/decorators.js" instead of individual subpaths.',
    },
];

/**
 * The `flat/recommended` rules of `eslint-plugin-wc` and `eslint-plugin-lit`. These cover
 * web-component class pitfalls and lit-html template correctness that oxlint's built-in rules do
 * not.
 */
export const WebComponentRules: Record<string, unknown> = {
    "no-restricted-imports": [
        "error",
        {
            patterns: LitRestrictedImportPatterns,
        },
    ],

    // eslint-plugin-wc — flat/recommended
    "wc/no-constructor-attributes": "error",
    "wc/no-invalid-element-name": "error",
    "wc/no-self-class": "error",

    // eslint-plugin-lit — flat/recommended
    "lit/attribute-value-entities": "error",
    "lit/binding-positions": "error",
    "lit/no-duplicate-template-bindings": "error",
    "lit/no-invalid-html": "error",
    "lit/no-legacy-template-syntax": "error",
    "lit/no-property-change-update": "error",
};
