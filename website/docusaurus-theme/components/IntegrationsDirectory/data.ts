import type { PropSidebarItem } from "@docusaurus/plugin-content-docs";
import { useDocsVersion } from "@docusaurus/plugin-content-docs/client";
import { usePluginData } from "@docusaurus/useGlobalData";
import { useMemo } from "react";

//#region Protocols

/**
 * Where links to the Topics site point. Matches the `remarkLinkRewrite` rule in the integrations
 * config.
 */
export const DOCS_URL = "https://docs.goauthentik.io";

export interface Protocol {
    id: string;
    /** Short name for filters and tiles. */
    label: string;
    /** Guides that configure this protocol. */
    count: number;
}

/** Shape of the global data set by `website/integrations/directory-plugin.mjs`. */
interface DirectoryData {
    /** Protocols used by at least one guide, most used first. */
    protocols: Protocol[];
    /** Protocol IDs per `<category>/<slug>`. */
    guides: Record<string, string[] | undefined>;
    /** Service website per `<category>/<slug>`, when the guide names one. */
    websites: Record<string, string | undefined>;
    /** Source guides from the Topics site. */
    sources?: {
        group: string;
        slug: string;
        label: string;
        protocols: string[];
        icon?: string;
    }[];
}

const NO_DATA: DirectoryData = { protocols: [], guides: {}, websites: {} };

function useDirectoryData(): DirectoryData {
    return (usePluginData("ak-integrations-directory") as DirectoryData | undefined) ?? NO_DATA;
}

//#endregion

//#region Guides

export interface Integration {
    category: string;
    /** Guide folder name, which is also the icon folder name. */
    slug: string;
    label: string;
    href: string;
    /** Protocol IDs, for filtering. */
    protocols: readonly string[];
    /** Protocol labels, for display. */
    protocolLabels: readonly string[];
    /** Icon path without the `/<theme>.svg` suffix, when not from the integration icons CDN. */
    icon?: string;
}

/** The sidebar in `integrations/sidebar.mjs` that lists every guide. */
const SIDEBAR = "integrations";

/** Matches `<category>/<slug>/index`, the doc ID of every integration guide. */
const GUIDE_DOC_ID = /^([^/]+)\/([^/]+)\/index$/;

export interface Guide {
    slug: string;
    /** Service name, from the sidebar. */
    label: string;
    /** Category folder name, as the landing page's category filter takes it. */
    category: string;
    categoryLabel: string;
    /** Protocol labels, for display. */
    protocolLabels: readonly string[];
    website?: string;
}

/**
 * The integration guide with this doc ID, or `null` for any other page. Only the integrations
 * site has the directory plugin, so pages on the other sites always get `null`.
 */
export function useGuide(docId: string): Guide | null {
    const data = useDirectoryData();
    const sidebar = useDocsVersion().docsSidebars[SIDEBAR];
    const [, category, slug] = GUIDE_DOC_ID.exec(docId) ?? [];
    const key = `${category}/${slug}`;
    const protocols = data.guides[key];

    if (!category || !slug || !protocols) return null;

    const labels = new Map(data.protocols.map(({ id, label }) => [id, label]));
    const guide: Guide = {
        slug,
        label: slug,
        category,
        categoryLabel: category,
        protocolLabels: protocols.map((id) => labels.get(id) ?? id),
        website: data.websites[key],
    };

    // Guides hide the sidebar, so read the labels from the version's copy of it.
    for (const item of sidebar ?? []) {
        if (item.type !== "category") continue;

        const link = item.items.find((child) => child.type === "link" && child.docId === docId);

        if (link?.type === "link") {
            guide.label = link.label;
            guide.categoryLabel = item.label;
            break;
        }
    }

    return guide;
}

/**
 * Lists every integration guide in the integrations sidebar, with metadata from the guide source.
 *
 * Reads the sidebar from the version so the list doesn't depend on which sidebar the page shows.
 * Docusaurus flattens single-page categories into links, so guides are `link` items
 * with a `docId`, nested in the category entries from `categories.mjs`.
 */
export function useIntegrations(): readonly Integration[] {
    const sidebar = useDocsVersion().docsSidebars[SIDEBAR];
    const data = useDirectoryData();

    return useMemo(() => {
        const labels = new Map(data.protocols.map(({ id, label }) => [id, label]));
        const guides: Integration[] = [];

        const visit = (item: PropSidebarItem) => {
            if (item.type === "category") {
                item.items.forEach(visit);
                return;
            }

            if (item.type !== "link" || !item.docId) return;

            const [, category, slug] = GUIDE_DOC_ID.exec(item.docId) ?? [];

            if (!category || !slug) return;

            const protocols = data.guides[`${category}/${slug}`] ?? [];

            guides.push({
                category,
                slug,
                label: item.label,
                href: item.href,
                protocols,
                protocolLabels: protocols.map((id) => labels.get(id) ?? id),
            });
        };

        sidebar?.forEach(visit);

        return guides.sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }));
    }, [sidebar, data]);
}

/**
 * Source guides on the Topics site, shaped like guides so they render as the same tiles. The
 * `category` is the source group, such as `social-logins`.
 */
export function useSources(): readonly Integration[] {
    const data = useDirectoryData();

    return useMemo(() => {
        const labels = new Map(data.protocols.map(({ id, label }) => [id, label]));

        return (data.sources ?? [])
            .map(({ group, slug, label, protocols, icon }) => ({
                category: group,
                slug,
                label,
                icon,
                href: `${DOCS_URL}/users-sources/sources/${group}/${slug}/`,
                protocols,
                protocolLabels: protocols.map((id) => labels.get(id) ?? id),
            }))
            .sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }));
    }, [data]);
}

//#endregion

//#region Filters

export interface Filters {
    query: string;
    category: string;
}

export const EMPTY_FILTERS: Filters = { query: "", category: "" };

export function normalize(value: string): string {
    return value.toLowerCase().replace(/[^a-z0-9]/g, "");
}

export function matches(
    integration: Integration,
    { query, category }: Filters,
    categoryLabel: string,
): boolean {
    if (category && integration.category !== category) return false;

    const needle = normalize(query);

    if (!needle) return true;

    return [integration.label, integration.slug, categoryLabel].some((value) =>
        normalize(value).includes(needle),
    );
}

//#endregion
