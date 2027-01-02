import "#admin/components/ak-event-timeline";
import { timelineEvents } from "./EventTimeline.fixtures";

import { EventWithContext } from "#common/events";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface Args {
    events: EventWithContext[];
    compact?: boolean;
    narrow?: boolean;
    noExpansion?: boolean;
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
    render: ({ events, compact, narrow, noExpansion }) =>
        html`<div style="padding: 1rem; background: var(--ak-global--color--surface)">
            <ak-event-timeline
                .events=${events}
                ?compact=${compact}
                ?narrow=${narrow}
                ?no-expansion=${noExpansion}
            ></ak-event-timeline>
        </div>`,
};

export default metadata;

type Story = StoryObj<Args>;

export const Default: Story = { args: { events: timelineEvents } };

export const Compact: Story = { args: { events: timelineEvents, compact: true } };

const narrowContainer: Story["decorators"] = (story) =>
    html`<div style="max-width: 22rem">${story()}</div>`;

export const Narrow: Story = {
    args: { events: timelineEvents, narrow: true },
    decorators: narrowContainer,
};

export const NarrowCompact: Story = {
    args: { events: timelineEvents, narrow: true, compact: true },
    decorators: narrowContainer,
};

export const NoExpansion: Story = { args: { events: timelineEvents, noExpansion: true } };

export const Empty: Story = { args: { events: [] } };
