import "#elements/ak-timeline";
import { timelineEvents } from "./story-fixtures";

import { AppEvent } from "#elements/ak-timeline";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface Args {
    events: AppEvent[];
}

const metadata: Meta<Args> = {
    title: "Elements / <ak-timeline>",
    component: "ak-timeline",
    parameters: {
        docs: { description: { component: "A generic day-by-day timeline for events" } },
    },
    render: ({ events }) =>
        html`<div style="padding: 1rem; background: var(--ak-global--color--surface)">
            <ak-timeline .events=${events}></ak-timeline>
        </div>`,
};

export default metadata;

type Story = StoryObj<Args>;

export const Default: Story = { args: { events: timelineEvents } };

export const Empty: Story = { args: { events: [] } };
