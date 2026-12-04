import "#admin/admin-overview/cards/SyncStatusCard";
import { plural } from "#common/ui/locale/plurals";

import type { StatusGroup } from "#admin/admin-overview/cards/StatusRollupCard";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

type SyncState = "synced" | "syncing" | "overdue" | "failed";

interface SyncStatusCardArgs {
    groups: StatusGroup<SyncState>[];
}

const meta: Meta<SyncStatusCardArgs> = {
    title: "Admin / Overview / Sync Status Card",
    component: "ak-admin-status-card-sync",
};

export default meta;

type Story = StoryObj<SyncStatusCardArgs>;

const render = (getPrimaryValue: () => Promise<StatusGroup<SyncState>[]>) =>
    html`<ak-admin-status-card-sync
        .getPrimaryValue=${getPrimaryValue}
    ></ak-admin-status-card-sync>`;

const Template: Story = {
    render: ({ groups }) => render(() => Promise.resolve(groups)),
};

const group = (label: string, counts: Partial<Record<SyncState, number>>) => {
    const total = Object.values(counts).reduce((sum, n) => sum + (n ?? 0), 0);

    const detail = plural(total, {
        one: () => "1 integration",
        other: () => `${total} integrations`,
    });

    return { label, detail, counts };
};

// The real card always returns all five integration types; unused ones have zero counts
// and are hidden from the per-type list.
const none = [
    group("SCIM Provider", {}),
    group("Google Workspace Provider", {}),
    group("Microsoft Entra Provider", {}),
    group("LDAP Source", {}),
    group("Kerberos Source", {}),
];

export const AllSynced: Story = {
    ...Template,
    args: {
        groups: [
            group("SCIM Provider", { synced: 3 }),
            ...none.slice(1, 3),
            group("LDAP Source", { synced: 1, syncing: 1 }),
            none[4],
        ],
    },
};

export const NeedsAttention: Story = {
    ...Template,
    args: {
        groups: [
            group("SCIM Provider", { synced: 2, failed: 1 }),
            group("Google Workspace Provider", { syncing: 1 }),
            group("Microsoft Entra Provider", { overdue: 2 }),
            group("LDAP Source", { synced: 1 }),
            group("Kerberos Source", { failed: 1, overdue: 1 }),
        ],
    },
};

export const NothingConfigured: Story = { ...Template, args: { groups: none } };

export const Loading: Story = { render: () => render(() => new Promise(() => {})) };

export const Failed: Story = {
    render: () => render(() => Promise.reject(new Error("Connection refused"))),
};
