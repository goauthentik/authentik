/**
 * @file Markdown plugin for ESBuild.
 *   Resolves `~docs/<page>.mdx` imports against `web/docs/i18n/<locale>/`.
 *   Each import becomes a module whose default export maps every locale that
 *   has a copy of the page to the URL of its compiled JSON envelope; the
 *   source locale is required, the rest are optional. `<ak-mdx>` picks the
 *   page's locale at runtime and falls back to the source locale.
 *   Each `.md` / `.mdx` file is compiled to HTML at build time. The compiled HTML uses
 *   `<ak-md-a>` and `<ak-alert>` custom elements so the runtime side can
 *   stamp the HTML directly into shadow DOM without any client-side
 *   JavaScript evaluation — this is what lets the page CSP drop
 *   `'unsafe-eval'`.
 *   The envelope is shipped via the `file` loader as
 *   `{ content, frontmatter, publicPath, publicDirectory }`, where `content`
 *   is pre-rendered HTML.
 */

import * as fs from "node:fs/promises";
import * as path from "node:path";

import { allLocales, sourceLocale } from "../../src/locale-codes.ts";
import { compileMarkdown } from "./compile.ts";

import type {
    OnLoadArgs,
    OnLoadResult,
    OnResolveArgs,
    OnResolveResult,
    Plugin,
    PluginBuild,
} from "esbuild";

const pluginName = "mdx-plugin";

export interface MDXPluginOptions {
    /**
     * Directory holding one subdirectory of embedded pages per locale.
     */
    i18nRoot: string;
}

export interface MdxPluginData {
    sourcePath: string | undefined;
    localeRoot: string;
}

type MDXOnLoadArgs = Omit<OnLoadArgs, "pluginData"> & { pluginData?: MdxPluginData };

const KnownLocales = new Set<string>(allLocales);

/**
 * Bundle markdown and MDX source into per-locale JSON modules.
 */
export function mdxPlugin({ i18nRoot }: MDXPluginOptions): Plugin {
    const docsPrefix = "~docs/";
    const pagePrefix = "~docs-page:";
    const namespace = "mdx-docs";

    async function readLocales(): Promise<string[]> {
        const entries = await fs.readdir(i18nRoot, { withFileTypes: true });
        const locales = entries.filter((entry) => entry.isDirectory()).map(({ name }) => name);

        for (const locale of locales) {
            if (!KnownLocales.has(locale)) {
                throw new Error(
                    `${path.join(i18nRoot, locale)}: "${locale}" is not a known locale`,
                );
            }
        }

        return locales;
    }

    function setup(build: PluginBuild) {
        let locales: Promise<string[]> | null = null;

        build.onStart(() => {
            locales = null;
        });

        build.onResolve({ filter: /^~docs\// }, (args) => ({
            path: args.path.slice(docsPrefix.length),
            namespace,
            pluginName,
        }));

        build.onLoad({ filter: /.*/, namespace }, async (args) => {
            locales ??= readLocales();

            const page = args.path;
            const available: string[] = [];

            for (const locale of await locales) {
                const exists = await fs.access(path.join(i18nRoot, locale, page)).then(
                    () => true,
                    () => false,
                );

                if (exists) available.push(locale);
            }

            if (!available.includes(sourceLocale)) {
                throw new Error(`~docs/${page}: missing from ${path.join(i18nRoot, sourceLocale)}`);
            }

            const imports = available.map(
                (locale, index) =>
                    `import l${index} from ${JSON.stringify(`${pagePrefix}${locale}/${page}`)};`,
            );

            const entries = available.map(
                (locale, index) => `${JSON.stringify(locale)}: l${index}`,
            );

            return {
                contents: `${imports.join("\n")}\nexport default { ${entries.join(", ")} };\n`,
                loader: "js",
                resolveDir: i18nRoot,
                // Adding a translation of this page should trigger a rebuild.
                watchDirs: (await locales).map((locale) =>
                    path.join(i18nRoot, locale, path.dirname(page)),
                ),
                pluginName,
            };
        });

        async function resolveListener(args: OnResolveArgs): Promise<OnResolveResult> {
            const [locale, ...rest] = args.path.slice(pagePrefix.length).split("/");
            const localeRoot = path.join(i18nRoot, locale);

            // We explicitly convert the MDX into a JSON object for rendering, so we include the
            // `sourcePath` as a separate field from the `path`, which points to our intended
            // output.
            const sourcePath = path.join(localeRoot, ...rest);

            return {
                path: sourcePath.replace(/\.mdx?$/, ".json"),
                pluginData: { sourcePath, localeRoot } satisfies MdxPluginData,
                pluginName,
            };
        }

        async function loadListener(args: MDXOnLoadArgs): Promise<OnLoadResult | undefined> {
            const sourcePath = args.pluginData?.sourcePath;

            if (!sourcePath || !args.pluginData) return undefined;

            const source = String(await fs.readFile(sourcePath));

            const publicPath = path.resolve(
                "/",
                path.relative(args.pluginData.localeRoot, sourcePath),
            );

            const publicDirectory = path.dirname(publicPath);
            const { html, frontmatter } = await compileMarkdown(source, publicDirectory);

            return {
                contents: JSON.stringify({
                    content: html,
                    frontmatter,
                    publicPath,
                    publicDirectory,
                }),
                loader: "file",
                // Since the resolved `.json` path is output, we have to specify the source to
                // watch.
                watchFiles: [sourcePath],
                pluginName,
            };
        }

        build.onResolve({ filter: /^~docs-page:/ }, resolveListener);
        build.onLoad({ filter: /\.json$/ }, loadListener);
    }

    return {
        name: pluginName,
        setup,
    };
}
