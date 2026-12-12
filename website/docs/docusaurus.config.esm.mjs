/**
 * @import { UserThemeConfig, UserThemeConfigExtra } from "@goauthentik/docusaurus-config";
 *
 * @import {AKReleasesPluginOptions} from "@goauthentik/docusaurus-theme/releases/common"
 * @import { NormalizedSidebar, NormalizedSidebarItemCategory, SidebarItemsGeneratorArgs } from "@docusaurus/plugin-content-docs/src/sidebars/types.ts";
 * @file Docusaurus Documentation config.
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import topics from "./topics.mjs";

import { createDocusaurusConfig, DocusaurusURL } from "@goauthentik/docusaurus-config";
import { brandAssetsPlugin } from "@goauthentik/docusaurus-config/plugins/brand";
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

const rootStaticDirectory = resolve(__dirname, "..", "static");
const packageStaticDirectory = resolve(__dirname, "static");
const authentikModulePath = resolve(__dirname, "..", "..");

const releaseEnvironment = prepareReleaseEnvironment();

const redirectPlugins = await createRedirectPlugins(resolve(packageStaticDirectory, "_redirects"));

const ADVISORIES_DIR = "security/advisories";

/**
 * Build the security advisories sidebar: one category per `published` year, newest first, with
 * each page labelled by its `cve` frontmatter, or its GHSA ID when no CVE is assigned yet.
 *
 * @param {SidebarItemsGeneratorArgs["docs"]} docs
 *
 * @returns {NormalizedSidebarItemCategory[]}
 */
function createAdvisoryYearCategories(docs) {
    const advisories = docs
        .filter((doc) => doc.sourceDirName === ADVISORIES_DIR && !doc.id.endsWith("/index"))
        .map((doc) => {
            const { cve, published } = doc.frontMatter;
            // YAML parses an unquoted date into a Date object.
            const date =
                published instanceof Date ? published.toISOString().slice(0, 10) : published;

            if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
                throw new TypeError(`${doc.id}: "published" must be a YYYY-MM-DD date`);
            }

            if (cve !== undefined && (typeof cve !== "string" || !/^CVE-\d{4}-\d+$/.test(cve))) {
                throw new TypeError(`${doc.id}: "cve" must be a CVE ID, such as CVE-2026-12345`);
            }

            return {
                published: date,
                item: {
                    type: /** @type {const} */ ("doc"),
                    id: doc.id,
                    label: cve ?? doc.id.slice(ADVISORIES_DIR.length + 1),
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

export default /** @type {import("@docusaurus/types").Config} */ (
    createDocusaurusConfig(
        extendConfig({
            future: {
                faster: true,
            },
            clientModules: ["../docusaurus-theme/theme/utils/mermaid_icons.js"],
            url: DocusaurusURL.Docs,
            //#region Preset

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
                    },
                }),
            ],

            //#endregion

            //#region Plugins

            plugins: [
                brandAssetsPlugin({
                    rootStaticDirectory,
                    additionalAssets: [
                        [
                            resolve(authentikModulePath, "lifecycle/container/compose.yml"),
                            "compose.yml",
                        ],
                    ],
                }),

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
                    crossLinks: [
                        {
                            label: "Integrations",
                            url: new URL("llms.txt", DocusaurusURL.Integrations).toString(),
                        },
                    ],
                }),

                ...redirectPlugins,
            ],
            scripts: [
                {
                    "src": "https://analytics.a7k.io/script.js",
                    "defer": true,
                    "data-website-id": "df428c2a-89e3-4abe-8e2b-0cb84353a312",
                },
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
    )
);
