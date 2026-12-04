import { QuickAction, QuickActionsCard } from "#elements/cards/QuickActionsCard";
import { WithSession } from "#elements/mixins/session";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { discrim } from "#elements/utils/discrim";

import { msg } from "@lit/localize";
import { PropertyValues } from "lit";
import { customElement } from "lit/decorators.js";

export interface QuickLink {
    url: string;
    title: string;
}

const isQuickLink = (item: unknown): item is QuickLink =>
    typeof item === "object" &&
    item !== null &&
    "title" in item &&
    "url" in item &&
    typeof item.url === "string" &&
    typeof item.title === "string" &&
    item.title.trim() !== "";

export function parseQuickLinks(value: unknown, origin: string): QuickAction[] | null {
    if (!Array.isArray(value)) {
        return null;
    }

    const [valid, invalid] = discrim<QuickLink>(value, isQuickLink);

    invalid.forEach((fql) => {
        console.warn(`Quicklink entry ${JSON.stringify(fql)} is not valid.`);
    });

    const actions = valid.reduce((acc: QuickAction[], { url, title }: QuickLink): QuickAction[] => {
        if (!URL.canParse(url, origin)) {
            console.warn(`Quicklink url entry '${url}' does not parse as a URL`);

            return acc;
        }

        const newUrl = new URL(url, origin);

        if (newUrl.protocol !== "http:" && newUrl.protocol !== "https:") {
            console.warn(`Quicklink url entry '${url}' does not start with 'http:' or 'https:'`);

            return acc;
        }

        return [...acc, [title, newUrl.href, newUrl.origin !== origin]];
    }, []);

    return actions.length ? actions : null;
}

const DEFAULT_ACTIONS: QuickAction[] = [
    [
        msg("Create a new application"),
        toAdminInterface("core/applications", { "create-wizard": "application" }),
    ],
    [msg("Check the logs"), toAdminInterface("events/log")],
    [msg("Explore integrations"), "https://integrations.goauthentik.io/", true],
    [msg("Manage users"), toAdminInterface("identity/users")],
    [msg("Check the release notes"), import.meta.env.AK_DOCS_RELEASE_NOTES_URL, true],
];

@customElement("ak-admin-quick-actions-card")
export class AdminQuickActionsCard extends WithSession(QuickActionsCard) {
    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);

        if (changed.has("session")) {
            this.actions =
                parseQuickLinks(this.currentUser?.settings?.quick_links, window.location.origin) ??
                DEFAULT_ACTIONS;
        }
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-quick-actions-card": AdminQuickActionsCard;
    }
}
