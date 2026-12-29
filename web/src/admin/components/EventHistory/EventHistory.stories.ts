import "#admin/components/ak-event-history";
import { createPaginatedResponse } from "#common/api/responses";

import { timelineEvents } from "#admin/components/EventTimeline/EventTimeline.fixtures";

import { EventsApi } from "@goauthentik/api";

import type { Meta, StoryObj } from "@storybook/web-components";
import { ifDefined } from "lit-html/directives/if-defined.js";

import { html } from "lit";

type EventsList = EventsApi["eventsEventsList"];

interface Args {
    live: boolean;
}

const metadata: Meta<Args> = {
    title: "Components/<ak-event-history>",
    component: "ak-event-history",
    parameters: {
        docs: {
            description: {
                component:
                    "The event log as a searchable, filterable history. The API is stubbed here: the categories filter the sample events, but the search field does not.",
            },
        },
    },
    render: ({ live }) =>
        html`<div style="padding: 1rem; background: var(--ak-global--color--surface)">
            <ak-event-history live=${ifDefined(live)}></ak-event-history>
        </div>`,
};

export default metadata;

const story = (eventsEventsList: EventsList, args = {}): StoryObj => ({
    beforeEach: () => {
        const original = EventsApi.prototype.eventsEventsList;

        EventsApi.prototype.eventsEventsList = eventsEventsList;

        return () => {
            EventsApi.prototype.eventsEventsList = original;
        };
    },
    args: { ...args },
});

export const Default = story(async ({ actions } = {}) =>
    createPaginatedResponse(
        timelineEvents.filter(({ action }) => !actions || actions.includes(action)),
    ),
);

export const Live = story(
    async ({ actions } = {}) =>
        createPaginatedResponse(
            timelineEvents.filter(({ action }) => !actions || actions.includes(action)),
        ),
    { live: true },
);

export const Loading = story(() => new Promise(() => {}));

export const Failed = story(() => Promise.reject(new Error("The event log is unavailable.")));
