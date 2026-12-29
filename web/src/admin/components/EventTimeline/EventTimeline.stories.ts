import "#admin/components/ak-event-timeline";
import { timelineEvents } from "./EventTimeline.fixtures";

import { EventWithContext } from "#common/events";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface Args {
    events: EventWithContext[];
}

const metadata: Meta<Args> = {
    title: "Components/<ak-event-timeline>",
    component: "ak-event-timeline",
    parameters: {
        docs: {
            description: {
                component: "Renders a list of events as an outline, grouped by day.",
            },
        },
    },
    render: ({ events }) =>
        html`<div style="padding: 1rem; background: var(--ak-global--color--surface)">
            <ak-event-timeline .events=${events}></ak-event-timeline>
        </div>`,
};

export default metadata;

type Story = StoryObj<Args>;

export const Default: Story = { args: { events: timelineEvents } };

export const Empty: Story = { args: { events: [] } };
