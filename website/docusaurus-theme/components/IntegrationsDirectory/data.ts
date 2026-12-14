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
    /** Short name for tags and filters. */
    label: string;
}

/** Provider types, in the order filters show them. IDs match `directory-plugin.mjs`. */
export const PROTOCOLS: readonly Protocol[] = [
    { id: "oidc", label: "OAuth2/OIDC" },
    { id: "saml", label: "SAML" },
    { id: "ldap", label: "LDAP" },
    { id: "proxy", label: "Proxy" },
    { id: "scim", label: "SCIM" },
    { id: "radius", label: "RADIUS" },
    { id: "wsfed", label: "WS-Fed" },
];

export const PROTOCOL_LABELS: ReadonlyMap<string, string> = new Map(
    PROTOCOLS.map(({ id, label }) => [id, label]),
);

//#endregion

//#region Guides

export interface Integration {
    category: string;
    /** Guide folder name, which is also the icon folder name. */
    slug: string;
    label: string;
    href: string;
    protocols: readonly string[];
}

/**
 * Shape of the global data set by `website/integrations/directory-plugin.mjs`: protocol IDs per
 * guide.
 */
type GuideProtocols = Record<string, string[] | undefined>;

/**
 * Most visited guides, most visited first, from the integrations site analytics
 * (December 2026). Only orders decorative previews (the hub and icon rows), so a
 * stale list costs nothing; refresh it now and then.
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

const POPULARITY = new Map(POPULAR.map((slug, index) => [slug, index]));

/** Sorts popular guides first, in analytics order, and leaves the rest in place. */
export function byPopularity(a: Integration, b: Integration): number {
    return (POPULARITY.get(a.slug) ?? Infinity) - (POPULARITY.get(b.slug) ?? Infinity) || 0;
}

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
    const protocols = usePluginData("ak-integrations-directory") as GuideProtocols | undefined;

    return useMemo(() => {
        const guides: Integration[] = [];

        const visit = (item: PropSidebarItem) => {
            if (item.type === "category") {
                item.items.forEach(visit);
                return;
            }

            if (item.type !== "link" || !item.docId) return;

            const [, category, slug] = GUIDE_DOC_ID.exec(item.docId) ?? [];

            if (!category || !slug) return;

            guides.push({
                category,
                slug,
                label: item.label,
                href: item.href,
                protocols: protocols?.[`${category}/${slug}`] ?? [],
            });
        };

        sidebar?.forEach(visit);

        return guides.sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }));
    }, [sidebar, protocols]);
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
