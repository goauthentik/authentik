/**
 * @file Docusaurus Documentation config.
 *
 * @import { UserThemeConfig, UserThemeConfigExtra } from "@goauthentik/docusaurus-config";
 * @import { AKReleasesPluginOptions } from "@goauthentik/docusaurus-theme/releases/common"
 * @import { NormalizedSidebar, NormalizedSidebarItemCategory, SidebarItemsGeneratorArgs } from "@docusaurus/plugin-content-docs/src/sidebars/types.ts";
 */

import { cp } from "node:fs/promises";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import topics from "./topics.mjs";

import { createDocusaurusConfig, DocusaurusURL } from "@goauthentik/docusaurus-config";
import {
    createAlgoliaConfig,
    createClassicPreset,
    createLLMSPlugin,
    extendConfig,
} from "@goauthentik/docusaurus-theme/config";
import { createRedirectPlugins } from "@goauthentik/docusaurus-theme/redirects/node";
import { prepareReleaseEnvironment } from "@goauthentik/docusaurus-theme/releases/node";
import { remarkLinkRewrite } from "@goauthentik/docusaurus-theme/remark";

const __dirname = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(import.meta.url);

const rootStaticDirectory = resolve(__dirname, "..", "static");
const packageStaticDirectory = resolve(__dirname, "static");
const authentikModulePath = resolve(__dirname, "..", "..");

const releaseEnvironment = prepareReleaseEnvironment();

//#region Copy static files

const brandFiles = new Map([
    [resolve(authentikModulePath, "lifecycle/container/compose.yml"), "compose.yml"],
    ["@goauthentik/brand-assets/icon.png", "img/icon.png"],
    ["@goauthentik/brand-assets/icon.svg", "img/icon.svg"],
    ["@goauthentik/brand-assets/social.png", "img/social.png"],
    // cspell:disable-next-line
    ["@goauthentik/brand-assets/icon_left_brand.svg", "img/icon_left_brand_colour.svg"],
    ["@goauthentik/brand-assets/icon_left_brand_white.svg", "img/icon_left_brand.svg"],
    // cspell:disable-next-line
    ["@goauthentik/brand-assets/icon_top_brand.svg", "img/icon_top_brand_colour.svg"],
    ["@goauthentik/brand-assets/icon_top_brand_white.svg", "img/icon_top_brand.svg"],
]);

await Promise.all(
    Array.from(brandFiles.entries(), async ([src, dest]) => {
        const srcPath = require.resolve(src);
        const destPath = resolve(rootStaticDirectory, dest);
        return cp(srcPath, destPath, { recursive: true });
    }),
);

const redirectPlugins = await createRedirectPlugins(resolve(packageStaticDirectory, "_redirects"));

<<<<<<< HEAD
//#endregion
=======
const ADVISORIES_DIR = "security/advisories";
>>>>>>> 21309522c (website/docs: move security advisories to security/advisories (#28754))

/**
 * Build the security advisories sidebar: one category per `published` year, newest first, with
 * each page labeled by its GHSA ID.
 *
<<<<<<< HEAD
 * @param {SidebarItemsGeneratorArgs} args
 * @returns {NormalizedSidebar}
 */
export function generateCVESidebar(args) {
    /** @type {{ [key: string]: NormalizedSidebarItemCategory}} */
    const yearCategories = {};
    args.docs
        .filter((item) => item.sourceDirName === "security/cves")
        .forEach((item) => {
            const matches = item.title.match(/CVE-(\d+)-/);
            if (!matches) {
                console.warn(`Could not extract year from CVE title: ${item.title}`);
                return;
=======
 * @param {SidebarItemsGeneratorArgs["docs"]} docs
 *
 * @returns {NormalizedSidebarItemCategory[]}
 */
function createAdvisoryYearCategories(docs) {
    const advisories = docs
        .filter((doc) => doc.sourceDirName === ADVISORIES_DIR && !doc.id.endsWith("/index"))
        .map((doc) => {
            const { published } = doc.frontMatter;
            // YAML parses an unquoted date into a Date object.
            const date =
                published instanceof Date ? published.toISOString().slice(0, 10) : published;

            if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
                throw new TypeError(`${doc.id}: "published" must be a YYYY-MM-DD date`);
>>>>>>> 21309522c (website/docs: move security advisories to security/advisories (#28754))
            }

            return {
                published: date,
                item: {
                    type: /** @type {const} */ ("doc"),
                    id: doc.id,
                    label: doc.id.slice(ADVISORIES_DIR.length + 1),
                },
            };
        })
        .sort(
            (a, b) =>
                b.published.localeCompare(a.published) || a.item.label.localeCompare(b.item.label),
        );

    /** @type {Map<string, NormalizedSidebarItemCategory>} */
    const years = new Map();

    for (const { published, item } of advisories) {
        const year = published.slice(0, 4);
        let category = years.get(year);

        if (!category) {
            category = {
                type: "category",
                label: year,
                collapsible: true,
                collapsed: true,
                items: [],
            };
            years.set(year, category);
        }

        category.items.push(item);
    }

    return [...years.values()];
}

/**
 * Replace the items of the category whose index page is the advisories landing page.
 *
 * @param {NormalizedSidebar} items
 * @param {NormalizedSidebarItemCategory[]} advisoryItems
 *
 * @returns {{ items: NormalizedSidebar; found: boolean }}
 */
function replaceAdvisoryItems(items, advisoryItems) {
    let found = false;

    const replaced = items.map((item) => {
        if (item.type !== "category") return item;

        if (item.link?.type === "doc" && item.link.id === `${ADVISORIES_DIR}/index`) {
            found = true;
            return { ...item, items: advisoryItems };
        }

        const nested = replaceAdvisoryItems(item.items, advisoryItems);
        found ||= nested.found;

        return { ...item, items: nested.items };
    });

    return { items: replaced, found };
}

//#region Configuration

export default createDocusaurusConfig(
    extendConfig({
        future: {
            faster: true,
        },
        clientModules: ["../docusaurus-theme/theme/utils/mermaid_icons.js"],
        url: DocusaurusURL.Docs,
        //#region Preset

<<<<<<< HEAD
        presets: [
            createClassicPreset({
                pages: false,
                docs: {
                    sidebarItemsGenerator: async ({ defaultSidebarItemsGenerator, ...args }) => {
                        const sidebarItems = await defaultSidebarItemsGenerator(args);
                        if (args.item.dirName === "security/cves") {
                            return generateCVESidebar(args);
                        }
                        return sidebarItems;
=======
            presets: [
                createClassicPreset({
                    pages: false,
                    docs: {
                        sidebarItemsGenerator: async ({
                            defaultSidebarItemsGenerator,
                            ...args
                        }) => {
                            const sidebarItems = await defaultSidebarItemsGenerator(args);

                            if (args.item.dirName !== "security") return sidebarItems;

                            const { items, found } = replaceAdvisoryItems(
                                sidebarItems,
                                createAdvisoryYearCategories(args.docs),
                            );

                            if (!found) {
                                throw new Error(
                                    `Sidebar category for ${ADVISORIES_DIR}/index not found`,
                                );
                            }

                            return items;
                        },
                        exclude: [
                            /**
                             * Exclude previously generated API docs.
                             *
                             * @expires 2025-12-01
                             */
                            "**/developer-docs/api/reference/**",
                        ],
                        routeBasePath: "/",
                        path: ".",

                        sidebarPath: "./sidebar.mjs",
                        showLastUpdateTime: false,
                        editUrl: "https://github.com/goauthentik/authentik/edit/main/website/docs/",

                        //#region Docs Plugins

                        beforeDefaultRemarkPlugins: [
                            remarkLinkRewrite([
                                ["/api", "https://api.goauthentik.io"],
                                ["/integrations", DocusaurusURL.Integrations],
                            ]),
                        ],
>>>>>>> 21309522c (website/docs: move security advisories to security/advisories (#28754))
                    },
                    exclude: [
                        /**
                         * Exclude previously generated API docs.
                         *
                         * @expires 2025-12-01
                         */
                        "**/developer-docs/api/reference/**",
                    ],
                    routeBasePath: "/",
                    path: ".",

                    sidebarPath: "./sidebar.mjs",
                    showLastUpdateTime: false,
                    editUrl: "https://github.com/goauthentik/authentik/edit/main/website/docs/",

                    //#region Docs Plugins

                    beforeDefaultRemarkPlugins: [
                        remarkLinkRewrite([
                            ["/api", "https://api.goauthentik.io"],
                            ["/integrations", DocusaurusURL.Integrations],
                        ]),
                    ],
                },
            }),
        ],
        scripts: [
            {
                "src": "https://analytics.a7k.io/script.js",
                "defer": true,
                "data-website-id": "df428c2a-89e3-4abe-8e2b-0cb84353a312",
            },
        ],

        //#endregion

        //#region Plugins

        plugins: [
            [
                "@goauthentik/docusaurus-theme/releases/plugin",
                /** @type {AKReleasesPluginOptions} */ ({
                    docsDirectory: __dirname,
                    environment: releaseEnvironment,
                }),
            ],

            createLLMSPlugin({
                sections: [{ path: ".", routeBasePath: "/" }],
                groupBy: "topic",
                // Normalized section headings for the top-level topics.
                categories: topics,
                // Split the glossary out of "Core Concepts" into its own section.
                regroup: [["core/glossary", "glossary"]],
                crossLinks: [
                    {
                        label: "Integrations",
                        url: new URL("llms.txt", DocusaurusURL.Integrations).toString(),
                    },
                ],
            }),

            ...redirectPlugins,
        ],

        //#endregion

        //#region Theme

        themes: ["@goauthentik/docusaurus-theme", "@docusaurus/theme-mermaid"],

        themeConfig: /** @type {UserThemeConfig & UserThemeConfigExtra} */ ({
            algolia: createAlgoliaConfig({
                externalUrlRegex: /^(?:https?:\/\/)(?!docs\.goauthentik.io)/.source,
            }),

            image: "img/social.png",
            navbarReplacements: {
                DOCS_URL: "/",
            },
            navbar: {
                logo: {
                    alt: "authentik logo",
                    src: "img/icon_left_brand.svg",
                    href: "https://goauthentik.io/",
                    target: "_self",
                },
            },
        }),

        //#endregion
    }),
);
