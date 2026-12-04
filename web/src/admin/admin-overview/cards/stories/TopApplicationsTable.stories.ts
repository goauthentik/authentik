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

const app = (name: string, countedEvents: number): EventTopPerUser => ({
    application: { name },
    countedEvents,
    uniqueUsers: Math.ceil(countedEvents / 4),
});

export const WithApplications: Story = {
    ...Template,
    args: {
        applications: [
            app("Steam", 412),
            app("Fur Affinity", 305),
            app("Reddit", 188),
            app("Something Awful", 97),
            app("Fark", 42),
            app("Boss Button", 7),
        ],
    },
};

export const SingleApplication: Story = {
    ...Template,
    args: { applications: [app("𝕏itter", 12)] },
};

export const Empty: Story = { ...Template, args: { applications: [] } };
