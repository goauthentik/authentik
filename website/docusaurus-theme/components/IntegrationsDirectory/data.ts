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
}

const NO_DATA: DirectoryData = { protocols: [], guides: {} };

function useDirectoryData(): DirectoryData {
    return (usePluginData("ak-integrations-directory") as DirectoryData | undefined) ?? NO_DATA;
}

/** Protocols the guides configure, most used first, as found by the directory plugin. */
export function useProtocols(): readonly Protocol[] {
    return useDirectoryData().protocols;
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
}

/**
 * Most visited guides, most visited first, from the integrations site analytics
 * (December 2026). Only picks the names in the lead and some hub icons, so a stale
 * list costs nothing; refresh it now and then.
 */
export const POPULAR: readonly string[] = [
    "jellyfin",
    "immich",
    "home-assistant",
    "nextcloud",
    "proxmox-ve",
    "vaultwarden",
    "radarr",
    "sonarr",
    "grafana",
    "paperless-ngx",
    "forgejo",
    "seerr",
    "tailscale",
    "postgresql",
    "dashy",
    "homarr",
    "open-webui",
    "affine",
    "gitea",
    "wg-easy",
    "claude-code",
    "opencloud",
    "opnsense",
    "pangolin",
    "chatgpt",
    "mealie",
    "bitwarden",
    "sssd",
    "netbird",
    "gitlab",
    "apple",
];

/** The sidebar in `integrations/sidebar.mjs` that lists every guide. */
const SIDEBAR = "integrations";

/** Matches `<category>/<slug>/index`, the doc ID of every integration guide. */
const GUIDE_DOC_ID = /^([^/]+)\/([^/]+)\/index$/;

/**
 * Lists every integration guide in the integrations sidebar, with metadata from the guide source.
 *
 * Reads the sidebar from the version, not the page, because the landing page hides its sidebar.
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

//#endregion

//#region Filters

export interface Filters {
    query: string;
    protocol: string;
    category: string;
}

export const EMPTY_FILTERS: Filters = { query: "", protocol: "", category: "" };

export function normalize(value: string): string {
    return value.toLowerCase().replace(/[^a-z0-9]/g, "");
}

export function matches(
    integration: Integration,
    { query, protocol, category }: Filters,
    categoryLabel: string,
): boolean {
    if (protocol && !integration.protocols.includes(protocol)) return false;
    if (category && integration.category !== category) return false;

    const needle = normalize(query);

    if (!needle) return true;

    return [integration.label, integration.slug, categoryLabel].some((value) =>
        normalize(value).includes(needle),
    );
}

//#endregion
