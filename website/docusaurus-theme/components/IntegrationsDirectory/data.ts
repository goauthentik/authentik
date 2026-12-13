import type { PropSidebarItem } from "@docusaurus/plugin-content-docs";
import { useDocsSidebar } from "@docusaurus/plugin-content-docs/client";
import { usePluginData } from "@docusaurus/useGlobalData";
import { useMemo } from "react";

//#region Protocols

/** Where `/docs` links point. Matches the `remarkLinkRewrite` rule in the integrations config. */
const DOCS_URL = "https://docs.goauthentik.io";

export interface Protocol {
    id: string;
    /** Short name for tags and filters. */
    label: string;
    /** Provider documentation on the Topics site. */
    docs: string;
    /** One sentence on when a service needs this provider. */
    summary: string;
}

/** Provider types, in the order filters and cards show them. IDs match `directory-plugin.mjs`. */
export const PROTOCOLS: readonly Protocol[] = [
    {
        id: "oidc",
        label: "OAuth2/OIDC",
        docs: `${DOCS_URL}/add-secure-apps/providers/oauth2/`,
        summary: "Web and mobile apps with an OpenID Connect or OAuth2 sign-in option.",
    },
    {
        id: "saml",
        label: "SAML",
        docs: `${DOCS_URL}/add-secure-apps/providers/saml/`,
        summary: "Enterprise and SaaS apps that accept an external SAML identity provider.",
    },
    {
        id: "ldap",
        label: "LDAP",
        docs: `${DOCS_URL}/add-secure-apps/providers/ldap/`,
        summary: "Storage, network gear, and other software that checks users against a directory.",
    },
    {
        id: "proxy",
        label: "Proxy",
        docs: `${DOCS_URL}/add-secure-apps/providers/proxy/`,
        summary: "Apps with no single sign-on support. authentik sits in front and signs users in.",
    },
    {
        id: "scim",
        label: "SCIM",
        docs: `${DOCS_URL}/add-secure-apps/providers/scim/`,
        summary:
            "Creates, updates, and removes users and groups in the app as they change in authentik.",
    },
    {
        id: "radius",
        label: "RADIUS",
        docs: `${DOCS_URL}/add-secure-apps/providers/radius/`,
        summary: "VPNs, Wi-Fi, and network devices that authenticate users over RADIUS.",
    },
    {
        id: "wsfed",
        label: "WS-Fed",
        docs: `${DOCS_URL}/add-secure-apps/providers/wsfed/`,
        summary: "Microsoft services that sign users in with WS-Federation.",
    },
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
    /** Regularly tested by the authentik team. */
    tested: boolean;
}

/** Shape of the global data set by `website/integrations/directory-plugin.mjs`. */
type GuideMetadata = Record<string, { supportLevel: string; protocols: string[] } | undefined>;

/** Matches `<category>/<slug>/index`, the doc ID of every integration guide. */
const GUIDE_DOC_ID = /^([^/]+)\/([^/]+)\/index$/;

/**
 * Lists every integration guide in the current sidebar, with metadata from the guide source.
 *
 * Docusaurus flattens single-page categories into links, so guides are `link` items
 * with a `docId`, nested in the category entries from `categories.mjs`.
 */
export function useIntegrations(): readonly Integration[] {
    const sidebar = useDocsSidebar();
    const metadata = usePluginData("ak-integrations-directory") as GuideMetadata | undefined;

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

            const meta = metadata?.[`${category}/${slug}`];

            guides.push({
                category,
                slug,
                label: item.label,
                href: item.href,
                protocols: meta?.protocols ?? [],
                tested: meta?.supportLevel === "authentik",
            });
        };

        sidebar?.items.forEach(visit);

        return guides.sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }));
    }, [sidebar, metadata]);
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
