import "#admin/admin-overview/cards/AdminQuickActionsCard";
import type { SessionUser, UserSelf } from "@goauthentik/api";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface AdminQuickActionsCardArgs {
    quickLinks?: unknown;
}

const meta: Meta<AdminQuickActionsCardArgs> = {
    title: "Admin / Overview / Admin Quick Actions Card",
    component: "ak-admin-quick-actions-card",
};

export default meta;

type Story = StoryObj<AdminQuickActionsCardArgs>;

// Storybook has no session provider, so the session is set on the element directly.
const session = (quickLinks: unknown): SessionUser => {
    const user = { settings: { quick_links: quickLinks } } as unknown as UserSelf;

    return { user, users: [user] };
};

const Template: Story = {
    render: ({ quickLinks }) =>
        html`<ak-admin-quick-actions-card
            .session=${session(quickLinks)}
        ></ak-admin-quick-actions-card>`,
};

export const Default: Story = { ...Template, args: { quickLinks: undefined } };

export const UserQuickLinks: Story = {
    ...Template,
    args: {
        quickLinks: [
            { url: "https://docs.goauthentik.io", title: "Documentation" },
            { url: "https://reddit.com/r/authentik", title: "Reddit Help" },
            { url: "/if/admin/#/events/log", title: "Event log" },
        ],
    },
};

// Unusable entries are dropped; with none left the card falls back to the defaults.
export const InvalidQuickLinks: Story = {
    ...Template,
    name: "Invalid Quick Links (check the console for warnings)",
    args: { quickLinks: [{ url: "javascript:alert(1)", title: "Script" }, { title: "No URL" }] },
};
