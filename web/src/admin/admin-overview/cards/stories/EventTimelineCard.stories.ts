import "#admin/admin-overview/cards/EventTimelineCard";
import { createPaginatedResponse } from "#common/api/responses";

import { timelineEvents } from "#admin/components/EventTimeline/EventTimeline.fixtures";

import { EventsApi } from "@goauthentik/api";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

type EventsList = EventsApi["eventsEventsList"];

const meta: Meta = {
    title: "Admin / Overview / Event Timeline Card",
    component: "ak-event-timeline-card",
    // The dashboard limits the card's height; without a limit here the events would not scroll.
    render: () => html`<ak-event-timeline-card style="height: 24rem"></ak-event-timeline-card>`,
};

export default meta;

const story = (eventsEventsList: EventsList): StoryObj => ({
    beforeEach: () => {
        const original = EventsApi.prototype.eventsEventsList;

        EventsApi.prototype.eventsEventsList = eventsEventsList;

        return () => {
            EventsApi.prototype.eventsEventsList = original;
        };
    },
});

export const WithEvents = story(async () => createPaginatedResponse(timelineEvents));

export const Empty = story(async () => createPaginatedResponse());

export const Loading = story(() => new Promise(() => {}));

export const Failed = story(() => Promise.reject(new Error("The event log is unavailable.")));
