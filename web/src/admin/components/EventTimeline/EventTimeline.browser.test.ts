import "#admin/components/ak-event-timeline";
import "#styles/if/authenticated/index.global.css";
import { EventTimeline } from "./EventTimeline.component";
import { timelineEvents } from "./EventTimeline.fixtures";

import { EventWithContext } from "#common/events";

import type { EventActions } from "@goauthentik/api";

import { afterEach, describe, expect, it } from "vitest";
import { page } from "vitest/browser";

const mounted = new Set<HTMLElement>();

async function mount(events: EventWithContext[] = timelineEvents): Promise<EventTimeline> {
    const element = new EventTimeline();

    element.events = events;
    document.body.appendChild(element);
    mounted.add(element);
    await element.updateComplete;

    return element;
}

const $$ = (element: EventTimeline, selector: string) =>
    Array.from(element.renderRoot.querySelectorAll<HTMLElement>(selector));

const texts = (element: EventTimeline, selector: string) =>
    $$(element, selector).map((node) => node.textContent?.replace(/\s+/g, " ").trim());

const event = (action: string, overrides: Partial<EventWithContext> = {}): EventWithContext => ({
    ...timelineEvents[0],
    pk: action,
    context: {},
    action: action as EventActions,
    ...overrides,
});

afterEach(() => {
    mounted.forEach((element) => element.remove());
    mounted.clear();
});

describe("ak-event-timeline: outline", () => {
    it("groups the events by local day, in the order given", async () => {
        const element = await mount();

        expect(texts(element, '[part="day-label"]')).toEqual([
            "Tuesday, November 10, 2026",
            "Monday, November 9, 2026",
        ]);

        expect($$(element, '[part="day"]').map((day) => day.querySelectorAll("li").length)).toEqual(
            [4, 4],
        );
    });

    it("says who did what to which object, and from where", async () => {
        const element = await mount();
        const [summary] = texts(element, '[part="summary"]');

        expect(summary).toBe("akadmin · Model updated authentik Default Admin · 192.0.2.14");
    });

    it("names the user on whose behalf an event happened", async () => {
        const element = await mount();

        expect(texts(element, '[part="actor"]')[5]).toBe("bub On behalf of akadmin");
    });

    it("links each event to its own page", async () => {
        const element = await mount();
        const [link] = $$(element, 'a[part="action"]');

        expect(link.getAttribute("href")).toContain(`events/log/${timelineEvents[0].pk}`);
    });

    it("keeps a long or multi-line message on one line", async () => {
        const element = await mount([
            event("system_exception", {
                context: {
                    message:
                        "Traceback (most recent call last):\n  " +
                        'File "brains.py", line 1, in <module> '.repeat(8),
                },
            }),
        ]);

        element.style.width = "360px";

        const [message] = $$(element, '[part="message"]');

        expect(message.offsetHeight).toBeLessThan(
            2 * Number.parseFloat(getComputedStyle(message).lineHeight),
        );
    });

    it("ignores a message that isn't text", async () => {
        const element = await mount([event("login", { context: { message: ["a", "b"] } })]);

        expect($$(element, '[part="message"]')).toHaveLength(0);
    });

    it("shows an empty state when there are no events", async () => {
        const element = await mount([]);

        expect($$(element, "ak-empty-state")).toHaveLength(1);
        expect($$(element, '[part="day"]')).toHaveLength(0);
    });
});

describe("ak-event-timeline: markers", () => {
    it.each([
        ["login_failed", "danger", "--ak-global--color--danger"],
        ["model_deleted", "warning", "--ak-global--color--warning"],
        ["login", "info", "--ak-global--color--info"],
        // Not in the generated enum: the API doesn't guarantee that it will be.
        ["custom_brains", "info", "--ak-global--color--info"],
    ])("marks %s as %s", async (action, severity, token) => {
        const element = await mount([event(action)]);
        const [marker] = $$(element, '[part~="marker"]');
        const swatch = element.renderRoot.appendChild(document.createElement("span"));
        swatch.style.backgroundColor = `var(${token})`;

        expect(marker.part.contains(severity)).toBe(true);

        const { backgroundColor } = getComputedStyle(marker);

        expect(backgroundColor).not.toBe("rgba(0, 0, 0, 0)");
        expect(backgroundColor).toBe(getComputedStyle(swatch).backgroundColor);
    });
});

describe("ak-event-timeline: layout", () => {
    const left = (node: Element) => Math.round(node.getBoundingClientRect().left);

    it("aligns the markers of every day, whatever the width of the times", async () => {
        const element = await mount();

        expect(new Set($$(element, '[part~="marker"]').map(left)).size).toBe(1);
    });

    it("reflects narrow and compact properties to attributes", async () => {
        const element = await mount();

        element.narrow = true;
        element.compact = true;
        await element.updateComplete;

        expect(element.hasAttribute("narrow")).toBe(true);
        expect(element.hasAttribute("compact")).toBe(true);
    });

    it("does not overlap the marker and summary when no-expansion is set without narrow", async () => {
        const element = await mount();
        element.noExpansion = true;
        await element.updateComplete;

        const [marker] = $$(element, '[part~="marker"]');
        const [summary] = $$(element, '[part="summary"]');

        expect(marker.getBoundingClientRect().right).toBeLessThanOrEqual(
            summary.getBoundingClientRect().left,
        );
    });

    it("wraps the summary beneath the time only when narrow", async () => {
        const element = await mount();
        const [message] = $$(element, '[part="message"]');
        const time = message.closest("li")!.querySelector("time")!;

        expect(left(message)).toBeGreaterThan(left(time));

        element.toggleAttribute("narrow", true);

        expect(left(message)).toBe(left(time));
    });

    it.each([false, true])("aligns the details with the time (narrow: %s)", async (narrow) => {
        // A single event, so that its time fills the column.
        const element = await mount(timelineEvents.slice(0, 1));
        element.toggleAttribute("narrow", narrow);

        await page.getByRole("button", { name: /^Details of/ }).click();

        const [time] = $$(element, '[part="time"]');
        const [card] = $$(element, "ak-section-card");

        expect(left(card)).toBe(left(time));
    });
});

describe("ak-event-timeline: details", () => {
    it("renders an event's details only while it is expanded", async () => {
        const element = await mount();
        const toggle = page.getByRole("button", { name: /^Details of Model updated, 9:42/ });

        expect($$(element, "ak-event-info")).toHaveLength(0);

        await toggle.click();

        await expect.element(toggle).toHaveAttribute("aria-expanded", "true");
        expect($$(element, "ak-event-info")).toHaveLength(1);

        await toggle.click();

        await expect.element(toggle).toHaveAttribute("aria-expanded", "false");
        expect($$(element, "ak-event-info")).toHaveLength(0);
    });

    it("keeps an event expanded when newer ones arrive", async () => {
        const element = await mount(timelineEvents.slice(1));

        await page.getByRole("button", { name: /^Details of Model created/ }).click();
        element.events = timelineEvents;
        await element.updateComplete;

        const [details] = $$(element, "ak-event-info");

        expect(details.closest("li")?.textContent).toContain("Model created");
    });

    it.each([false, true])("cannot be expanded with no-expansion (narrow: %s)", async (narrow) => {
        const element = await mount();
        element.toggleAttribute("narrow", narrow);

        await page.getByRole("button", { name: /^Details of Model updated, 9:42/ }).click();
        expect($$(element, "ak-event-info")).toHaveLength(1);

        element.noExpansion = true;
        await element.updateComplete;

        expect($$(element, "ak-expansion-toggle")).toHaveLength(0);
        expect($$(element, "ak-event-info")).toHaveLength(0);
    });
});
