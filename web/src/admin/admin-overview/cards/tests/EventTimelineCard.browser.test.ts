import "#styles/if/authenticated/index.global.css";
import { EventTimelineCard } from "../EventTimelineCard";

import { createPaginatedResponse } from "#common/api/responses";

import { timelineEvents } from "#admin/components/EventTimeline/EventTimeline.fixtures";

import { EventsApi } from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

const eventsEventsList = vi.spyOn(EventsApi.prototype, "eventsEventsList");

function mount(): EventTimelineCard {
    const element = new EventTimelineCard();
    element.style.height = "200px";
    document.body.appendChild(element);

    return element;
}

const $ = (element: EventTimelineCard, selector: string) =>
    element.renderRoot.querySelector<HTMLElement>(selector);

afterEach(() => {
    document.querySelectorAll("ak-event-timeline-card").forEach((element) => element.remove());
    eventsEventsList.mockReset();
});

describe("ak-event-timeline-card", () => {
    it("shows a loading state until the events arrive", async () => {
        const { promise, resolve } =
            Promise.withResolvers<Awaited<ReturnType<EventsApi["eventsEventsList"]>>>();

        eventsEventsList.mockReturnValue(promise);

        const element = mount();
        await element.updateComplete;

        expect($(element, "ak-empty-state[default-label]")).not.toBeNull();
        expect($(element, "ak-event-timeline")).toBeNull();

        resolve(createPaginatedResponse(timelineEvents));

        await expect.poll(() => $(element, "ak-event-timeline")).not.toBeNull();
        expect($(element, "ak-empty-state")).toBeNull();
    });

    it("says why the events could not be fetched", async () => {
        eventsEventsList.mockRejectedValue(new Error("The server is on fire."));

        const element = mount();

        await expect
            .poll(() => $(element, "ak-empty-state [slot='body']")?.textContent)
            .toContain("The server is on fire.");

        expect($(element, "ak-event-timeline")).toBeNull();
    });

    it("scrolls the events inside the card", async () => {
        eventsEventsList.mockResolvedValue(createPaginatedResponse(timelineEvents));

        const element = mount();

        await expect
            .poll(() => {
                const body = $(element, '[part="card-body"]');

                return body && body.scrollHeight > body.clientHeight;
            })
            .toBe(true);

        expect(
            $(element, '[part="card-body"]')?.getBoundingClientRect().bottom,
        ).toBeLessThanOrEqual(element.getBoundingClientRect().bottom);
    });
});
