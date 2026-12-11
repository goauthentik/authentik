/**
 * @file Provides types for ESBuild "virtual modules" generated from
 *   MDX files. The bundler's `mdx-plugin` compiles each locale's copy of a
 *   page to HTML at build time and emits a JSON envelope per locale.
 */

declare module "~docs/*.mdx" {
    /**
     * URL of each locale's JSON envelope, keyed by language tag. The source
     * locale is always present.
     */
    const document: import("#elements/ak-mdx/locale").LocalizedDocument;
    export default document;
}
