import "#admin/components/ak-event-history";
import { EventHistory } from "./EventHistory.component";

import { createPaginatedResponse } from "#common/api/responses";
import { AKRefreshEvent, EventWithContext } from "#common/events";

import { timelineEvents } from "#admin/components/EventTimeline/EventTimeline.fixtures";

import { EventsApi } from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

const PAGE_SIZE = 50;
const POLL_INTERVAL_MS = 10_000;

/** Numbered events, newest (and highest) first, as the server sends them. */
const numbered = (count: number): EventWithContext[] =>
    Array.from({ length: count }, (_, index) => ({
        ...timelineEvents[0],
        pk: `${index}`,
        created: new Date(2026, 10, 10, 0, 0, index),
    })).reverse();

let log: EventWithContext[] = [];

const eventsEventsList = vi.fn<EventsApi["eventsEventsList"]>();

function mount({ live = false } = {}): EventHistory {
    const element = new EventHistory();
    element.live = live;
    document.body.appendChild(element);

    return element;
}

const pks = (element: EventHistory) =>
    element.renderRoot.querySelector("ak-event-timeline")?.events.map(({ pk }) => pk);

const pksOf = (events: EventWithContext[]) => events.map(({ pk }) => pk);

const older = (element: EventHistory) =>
    element.renderRoot.querySelector<HTMLButtonElement>('[part="older"]');

const refresh = (element: EventHistory) => element.dispatchEvent(new AKRefreshEvent());

beforeEach(() => {
    log = numbered(3);

    // Paginates by offset, as the server does.
    eventsEventsList.mockReset().mockImplementation(async ({ page: current = 1 } = {}) => {
        const response = createPaginatedResponse(
            log.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE),
        );

        response.pagination.next = log.length > current * PAGE_SIZE ? current + 1 : 0;

        return response;
    });

    vi.spyOn(EventsApi.prototype, "eventsEventsList").mockImplementation(eventsEventsList);
});

afterEach(() => {
    document.querySelectorAll("ak-event-history").forEach((element) => element.remove());
    vi.useRealTimers();
    vi.restoreAllMocks();
});

describe("ak-event-history: loading", () => {
    it("shows the newest events", async () => {
        const element = mount();

        await expect.poll(() => pks(element)).toEqual(["2", "1", "0"]);

        expect(eventsEventsList).toHaveBeenCalledWith(
            expect.objectContaining({ ordering: "-created", page: 1, pageSize: PAGE_SIZE }),
        );

        expect(older(element)).toBeNull();
    });

    it("shows why the first request failed", async () => {
        eventsEventsList.mockRejectedValue(new Error("Brains not found"));
        mount();

        await expect.element(page.getByText("Brains not found")).toBeVisible();
    });

    it("keeps the events when a later request fails", async () => {
        const element = mount();
        await expect.poll(() => pks(element)).toHaveLength(3);

        eventsEventsList.mockRejectedValue(new Error("Brains not found"));
        refresh(element);

        await expect.element(page.getByText("Brains not found")).toBeVisible();
        expect(pks(element)).toHaveLength(3);
    });
});

describe("ak-event-history: filters", () => {
    it("requests the actions of the selected category", async () => {
        mount();
        await page.getByRole("button", { name: "Failures" }).click();

        await expect
            .poll(() => eventsEventsList.mock.lastCall?.[0]?.actions)
            .toEqual(["login_failed", "suspicious_request", "authenticator_locked"]);

        await page.getByRole("button", { name: "All", exact: true }).click();

        await expect.poll(() => eventsEventsList.mock.lastCall?.[0]?.actions).toBeUndefined();
    });

    it("requests the search term on submit", async () => {
        mount();
        const search = page.getByRole("searchbox", { name: "Search events" });
        await search.fill("bub");
        search.element().closest("form")!.requestSubmit();

        await expect.poll(() => eventsEventsList.mock.lastCall?.[0]?.search).toBe("bub");
    });

    it("discards a response that arrives after the filter has changed", async () => {
        const slow = Promise.withResolvers<Awaited<ReturnType<EventsApi["eventsEventsList"]>>>();
        eventsEventsList.mockReturnValueOnce(slow.promise);

        const element = mount();
        await page.getByRole("button", { name: "Failures" }).click();
        await expect.poll(() => pks(element)).toEqual(["2", "1", "0"]);

        slow.resolve(createPaginatedResponse(numbered(1)));
        await slow.promise;
        await new Promise((resolve) => setTimeout(resolve));
        await element.updateComplete;

        expect(pks(element)).toEqual(["2", "1", "0"]);
    });
});

describe("ak-event-history: older events", () => {
    it("appends the next page", async () => {
        log = numbered(70);
        const element = mount();
        await expect.poll(() => pks(element)).toHaveLength(50);

        older(element)!.click();

        await expect.poll(() => pks(element)).toEqual(pksOf(log));
        expect(older(element)).toBeNull();
    });

    it("skips a page it already has", async () => {
        const all = numbered(150);
        // Fifty events arrive between the first page and the request for older ones.
        log = all.slice(50);
        const element = mount();
        await expect.poll(() => pks(element)).toHaveLength(50);

        log = all;
        older(element)!.click();

        await expect.poll(() => pks(element)).toEqual(pksOf(all.slice(50)));
    });

    it("keeps the older pages when new events arrive", async () => {
        const all = numbered(72);
        log = all.slice(2);
        const element = mount();
        await expect.poll(() => pks(element)).toHaveLength(50);
        older(element)!.click();
        await expect.poll(() => pks(element)).toHaveLength(70);

        log = all;
        refresh(element);

        await expect.poll(() => pks(element)).toEqual(pksOf(all));
    });

    it("starts over rather than leave a gap", async () => {
        const all = numbered(130);
        log = all.slice(60);
        const element = mount();
        await expect.poll(() => pks(element)).toHaveLength(50);
        older(element)!.click();
        await expect.poll(() => pks(element)).toHaveLength(70);

        log = all;
        refresh(element);

        await expect.poll(() => pks(element)).toEqual(pksOf(all.slice(0, 50)));
        expect(older(element)).not.toBeNull();
    });
});

describe("ak-event-history: live updates", () => {
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    });

    it("polls while live", () => {
        mount({ live: true });
        expect(eventsEventsList).toHaveBeenCalledTimes(1);

        vi.advanceTimersByTime(POLL_INTERVAL_MS);
        expect(eventsEventsList).toHaveBeenCalledTimes(2);
    });

    it("never polls unless live", () => {
        mount();

        vi.advanceTimersByTime(3 * POLL_INTERVAL_MS);
        expect(eventsEventsList).toHaveBeenCalledTimes(1);
    });

    it("stops when switched off, and catches up when switched on", async () => {
        const element = mount({ live: true });
        await element.updateComplete;
        const live = element.renderRoot.querySelector<HTMLInputElement>('[role="switch"]')!;

        live.click();
        vi.advanceTimersByTime(3 * POLL_INTERVAL_MS);
        expect(eventsEventsList).toHaveBeenCalledTimes(1);

        live.click();
        expect(eventsEventsList).toHaveBeenCalledTimes(2);
    });

    it("stops when removed from the page", () => {
        mount({ live: true }).remove();

        vi.advanceTimersByTime(3 * POLL_INTERVAL_MS);
        expect(eventsEventsList).toHaveBeenCalledTimes(1);
    });
});
