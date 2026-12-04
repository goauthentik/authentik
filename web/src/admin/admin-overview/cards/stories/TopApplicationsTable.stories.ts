import "#admin/admin-overview/cards/TopApplicationsTable";
import { createPaginatedResponse } from "#common/api/responses";

import { EventTopPerUser } from "@goauthentik/api";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface TopApplicationsTableArgs {
    applications: EventTopPerUser[];
}

const meta: Meta<TopApplicationsTableArgs> = {
    title: "Admin / Overview / Top Applications Table",
    component: "ak-top-applications-table",
};

export default meta;

type Story = StoryObj<TopApplicationsTableArgs>;

const Template: Story = {
    render: ({ applications }) =>
        html`<ak-top-applications-table
            .apiEndpoint=${() => Promise.resolve(createPaginatedResponse(applications))}
        ></ak-top-applications-table>`,
};

// The endpoint returns rows sorted by count, descending; the first row sets the bar maximum.
const app = (name: string, countedEvents: number): EventTopPerUser => ({
    application: { name },
    countedEvents,
    uniqueUsers: Math.ceil(countedEvents / 4),
});

export const WithApplications: Story = {
    ...Template,
    args: {
        applications: [
            app("Grafana", 412),
            app("GitLab", 305),
            app("Nextcloud", 188),
            app("Jellyfin", 97),
            app("Home Assistant", 42),
            app("Paperless-ngx", 7),
        ],
    },
};

export const SingleApplication: Story = {
    ...Template,
    args: { applications: [app("Grafana", 12)] },
};

export const Empty: Story = { ...Template, args: { applications: [] } };
