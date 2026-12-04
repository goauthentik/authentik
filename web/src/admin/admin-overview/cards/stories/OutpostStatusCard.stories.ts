import "#admin/admin-overview/cards/OutpostStatusCard";
import type { StatusGroup } from "#admin/admin-overview/cards/StatusRollupCard";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

type OutpostState = "healthy" | "outdated" | "unreachable";

interface OutpostStatusCardArgs {
    groups: StatusGroup<OutpostState>[];
}

const meta: Meta<OutpostStatusCardArgs> = {
    title: "Admin / Overview / Outpost Status Card",
    component: "ak-admin-status-card-outpost",
};

export default meta;

type Story = StoryObj<OutpostStatusCardArgs>;

// getPrimaryValue is replaced wholesale, so `detail` is pre-formatted here the way the
// card formats it from the outposts and health endpoints.
const render = (getPrimaryValue: () => Promise<StatusGroup<OutpostState>[]>) =>
    html`<ak-admin-status-card-outpost
        .getPrimaryValue=${getPrimaryValue}
    ></ak-admin-status-card-outpost>`;

const Template: Story = {
    render: ({ groups }) => render(() => Promise.resolve(groups)),
};

export const Healthy: Story = {
    ...Template,
    args: {
        groups: [
            { label: "Proxy", detail: "2 outposts · 3 instances", counts: { healthy: 3 } },
            { label: "LDAP", detail: "1 outpost · 2 instances", counts: { healthy: 2 } },
        ],
    },
};

export const NeedsAttention: Story = {
    ...Template,
    args: {
        groups: [
            {
                label: "Proxy",
                detail: "2 outposts · 4 instances",
                counts: { healthy: 3, outdated: 1 },
            },
            { label: "LDAP", detail: "1 outpost · 1 instance", counts: { unreachable: 1 } },
            { label: "RADIUS", detail: "1 outpost · 1 instance", counts: { healthy: 1 } },
            { label: "RAC", detail: "1 outpost · 2 instances", counts: { outdated: 2 } },
        ],
    },
};

export const NoOutposts: Story = { ...Template, args: { groups: [] } };

export const Loading: Story = { render: () => render(() => new Promise(() => {})) };

export const Failed: Story = {
    render: () => render(() => Promise.reject(new Error("Connection refused"))),
};
