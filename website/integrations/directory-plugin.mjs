/**
 * @file Collects per-guide metadata for the integrations landing page.
 *   The sidebar already gives each guide's label and URL. This plugin adds what only the
 *   guide source knows, the provider types it configures, and exposes them as global
 *   data: the protocols in use, most used first, and each guide's protocols keyed by
 *   `<category>/<slug>`.
 */

import { access, glob, readFile } from "node:fs/promises";
import { join } from "node:path";

/**
 * @typedef {object} ProtocolSummary
 * @property {string} id
 * @property {string} label Short name for filters and tiles.
 * @property {number} count Guides that configure this protocol.
 */

/**
 * @typedef {object} DirectoryData
 * @property {ProtocolSummary[]} protocols Protocols used by at least one guide, most used first.
 * @property {Record<string, string[]>} guides Protocol IDs per `<category>/<slug>`.
 * @property {Record<string, string>} websites Service website per `<category>/<slug>`, when the
 *   guide names one.
 * @property {SourceGuide[]} sources Source guides from the Topics site.
 */

/**
 * @typedef {object} SourceGuide
 * @property {string} group Folder under `users-sources/sources`, such as `social-logins`.
 * @property {string} slug
 * @property {string} label The page's sidebar label, or its title.
 * @property {string[]} protocols Protocol IDs the source uses, in `PROTOCOLS` order.
 * @property {string} [icon] Path of the web UI's icons for this source, without the
 *   `/<theme>.svg` suffix.
 */

/** Source guides on the Topics site, listed alongside the integrations. */
const SOURCES_DIR = "../docs/users-sources/sources";
const SOURCE_PATTERNS = ["social-logins/*/index.mdx", "directory-sync/*/index.mdx"];
const SOURCE_LABEL = /^sidebar_label:\s*["']?(.+?)["']?\s*$/m;
const SOURCE_TITLE = /^title:\s*["']?(.+?)["']?\s*$/m;
/** Source guides name the type they create, such as "OAuth Source" or "SAML source". */
const SOURCE_TYPE = /\b(oauth|openid connect|saml|ldap|scim) source\b/gi;

/** The web UI's source icons, served from the site root by `staticDirectories`. */
const SOURCE_ICONS_DIR = "../../web/authentik";

/**
 * Provider types a guide can configure, matched against its prose.
 *
 * @type {ReadonlyArray<readonly [id: string, label: string, pattern: RegExp]>}
 */
const PROTOCOLS = [
    ["oidc", "OAuth2/OIDC", /oauth2|openid|oidc/i],
    ["saml", "SAML", /saml/i],
    ["ldap", "LDAP", /ldap/i],
    ["proxy", "Proxy", /proxy/i],
    ["scim", "SCIM", /scim/i],
    ["radius", "RADIUS", /radius/i],
    ["wsfed", "WS-Fed", /ws-fed/i],
    ["webhook", "Webhook", /webhook/i],
];

/**
 * Guides name the provider they create as "select **<type>** as the provider type",
 * or as a bare "select **<type>**" when the type is a provider name.
 */
const PROVIDER_TYPE =
    /select \*\*([^*]+)\*\* as the provider type|select \*\*(OAuth2\/OpenID Connect|(?:SAML|LDAP|Proxy|SCIM|RADIUS) Provider)\*\*/gi;

/** Fallback for guides that describe the provider without that phrase. */
const PROVIDER_MENTION =
    /\b(oauth2\/openid connect|oauth2|saml|ldap|proxy|scim|radius|ws-federation) provider\b|\b(webhook) notification transport\b/gi;

/**
 * @param {Iterable<string>} names Provider names found in a guide.
 *
 * @returns {string[]} Protocol IDs, in `PROTOCOLS` order.
 */
function toProtocols(names) {
    const joined = Array.from(names).join("\n");

    return PROTOCOLS.filter(([, , pattern]) => pattern.test(joined)).map(([id]) => id);
}

/** The source line under the "What is …?" quote: `> -- https://example.com`. */
const WEBSITE = /^>\s*--\s*(https?:\/\/\S+)/m;

/**
 * @param {string} source Guide MDX source.
 *
 * @returns {string[]} Protocol IDs the guide configures.
 */
function parseGuide(source) {
    // Each pattern has one capture group that always matches, so the fallbacks never apply.
    const declared = Array.from(
        source.matchAll(PROVIDER_TYPE),
        (match) => match[1] ?? match[2] ?? "",
    );
    const mentioned = Array.from(
        source.matchAll(PROVIDER_MENTION),
        (match) => match[1] ?? match[2] ?? "",
    );

    // SCIM is usually a second provider set up alongside the sign-in one, and is
    // rarely introduced with the "provider type" phrase.
    const scim = mentioned.filter((name) => /scim/i.test(name));
    return toProtocols(declared.length ? [...declared, ...scim] : mentioned);
}

/**
 * Docusaurus types plugin modules as `Plugin<unknown>`, so the content type stays open here.
 *
 * @returns {import("@docusaurus/types").Plugin}
 */
export default function integrationsDirectoryPlugin(
    /** @type {import("@docusaurus/types").LoadContext} */ context,
) {
    const pattern = "*/*/index.mdx";

    return {
        name: "ak-integrations-directory",

        getPathsToWatch() {
            return [
                join(context.siteDir, pattern),
                ...SOURCE_PATTERNS.map((source) => join(context.siteDir, SOURCES_DIR, source)),
            ];
        },

        /** @returns {Promise<DirectoryData>} */
        async loadContent() {
            /** @type {Record<string, string[]>} */
            const guides = {};
            /** @type {Record<string, string>} */
            const websites = {};

            for await (const file of glob(pattern, {
                cwd: context.siteDir,
                exclude: (name) => name === "node_modules" || name === "template",
            })) {
                const source = await readFile(join(context.siteDir, file), "utf8");
                const guide = file.replace(/\/index\.mdx$/, "");
                const website = WEBSITE.exec(source)?.[1];

                guides[guide] = parseGuide(source);
                if (website && URL.canParse(website)) websites[guide] = website;
            }

            const used = Object.values(guides).flat();
            const protocols = PROTOCOLS.map(([id, label]) => ({
                id,
                label,
                count: used.filter((protocol) => protocol === id).length,
            }))
                .filter(({ count }) => count > 0)
                .sort((a, b) => b.count - a.count);

            const guideSlugs = new Set(Object.keys(guides).map((guide) => guide.split("/")[1]));
            /** @type {SourceGuide[]} */
            const sources = [];
            const sourcesDir = join(context.siteDir, SOURCES_DIR);

            for await (const file of glob(SOURCE_PATTERNS, { cwd: sourcesDir })) {
                const source = await readFile(join(sourcesDir, file), "utf8");
                const [group = "", slug = ""] = file.split("/");
                const label = (SOURCE_LABEL.exec(source) ?? SOURCE_TITLE.exec(source))?.[1] ?? slug;

                // Some sources, such as Google, split their setup across sub-pages.
                let text = source;
                for await (const page of glob(`${group}/${slug}/*/index.mdx`, {
                    cwd: sourcesDir,
                })) {
                    text += await readFile(join(sourcesDir, page), "utf8");
                }
                // `PROTOCOLS` matches the OAuth2 spelling.
                const protocols = toProtocols(
                    Array.from(text.matchAll(SOURCE_TYPE), ([, type = ""]) =>
                        type.replace(/^oauth$/i, "oauth2"),
                    ),
                );

                // Icon folders drop the hyphen: `entra-id` → `entraid`.
                const icon = `/sources/${slug.replaceAll("-", "")}`;
                // A service with its own guide keeps that guide's icon, so both tiles match.
                const hasIcon =
                    !guideSlugs.has(slug) &&
                    (await access(join(context.siteDir, SOURCE_ICONS_DIR, icon, "light.svg")).then(
                        () => true,
                        () => false,
                    ));

                sources.push({ group, slug, label, protocols, ...(hasIcon && { icon }) });
            }

            return { protocols, guides, websites, sources };
        },

        async contentLoaded({ content, actions }) {
            actions.setGlobalData(content);
        },
    };
}
