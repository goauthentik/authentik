import "../ak-crontab";
import { akCrontab, Crontab } from "../ak-crontab";

import { afterEach, describe, expect, it } from "vitest";

import { render } from "lit";

const mounted = new Set<HTMLElement>();

interface MountInit {
    value?: string | null;
    compact?: boolean;
}

async function mount(init: MountInit = {}): Promise<Crontab> {
    const container = document.body.appendChild(document.createElement("div"));
    mounted.add(container);

    const element = new Crontab();

    if (init.value !== undefined && init.value !== null) {
        element.setAttribute("value", init.value);
    }

    element.compact = init.compact ?? false;

    container.appendChild(element);
    await element.updateComplete;

    return element;
}

const part = (element: Crontab, name: "value" | "description") =>
    element.renderRoot.querySelector<HTMLElement>(`[part="${name}"]`);

const text = (element: Crontab, name: "value" | "description") =>
    part(element, name)?.textContent?.replace(/\s+/g, " ").trim();

afterEach(() => {
    mounted.forEach((container) => container.remove());
    mounted.clear();
});

describe("ak-crontab: rendering", () => {
    it("shows the cron string and its description", async () => {
        const element = await mount({ value: "*/5 * * * *" });

        expect(text(element, "value")).toBe("*/5 * * * *");
        expect(text(element, "description")).toBe("Every 5 minutes");
    });

    it("defaults to every minute", async () => {
        const element = await mount();

        expect(text(element, "value")).toBe("* * * * *");
        expect(text(element, "description")).toBe("Every minute");
    });

    it("describes a weekday schedule", async () => {
        const element = await mount({ value: "0 9 * * 1-5" });

        expect(text(element, "description")).toBe("At 09:00, Monday through Friday");
    });

    it("renders times in 24 hour format", async () => {
        const element = await mount({ value: "30 14 * * *" });

        expect(text(element, "description")).toBe("At 14:30");
    });

    it("updates when the value attribute changes", async () => {
        const element = await mount({ value: "*/5 * * * *" });

        element.setAttribute("value", "30 14 * * *");
        await element.updateComplete;

        expect(text(element, "value")).toBe("30 14 * * *");
        expect(text(element, "description")).toBe("At 14:30");
    });

    it("returns to the default schedule when the value attribute is removed", async () => {
        const element = await mount({ value: "*/5 * * * *" });

        element.removeAttribute("value");
        await element.updateComplete;

        expect(text(element, "value")).toBe("* * * * *");
        expect(text(element, "description")).toBe("Every minute");
    });
});

describe("ak-crontab: compact", () => {
    it("omits the cron string and keeps the description", async () => {
        const element = await mount({ value: "*/5 * * * *", compact: true });

        expect(part(element, "value")).toBeNull();
        expect(text(element, "description")).toBe("Every 5 minutes");
    });

    it("reflects the compact attribute", async () => {
        const element = await mount({ value: "*/5 * * * *" });

        element.setAttribute("compact", "");
        await element.updateComplete;

        expect(element.compact).toBe(true);
        expect(part(element, "value")).toBeNull();
    });
});

describe("ak-crontab: invalid input", () => {
    it.each([
        ["too few fields", "nope"],
        ["an empty string", ""],
        ["an out-of-range minute", "60 * * * *"],
        ["an out-of-range weekday", "0 0 * * 8"],
    ])("falls back to a message for %s", async (_label, value) => {
        const element = await mount({ value });

        expect(text(element, "description")).toBe("Cron string does not parse.");
    });

    it("still shows the offending string so it can be corrected", async () => {
        const element = await mount({ value: "nope" });

        expect(text(element, "value")).toBe("nope");
    });
});

describe("ak-crontab: akCrontab helper", () => {
    function renderHelper(options: Parameters<typeof akCrontab>[0]): Crontab {
        const container = document.body.appendChild(document.createElement("div"));
        mounted.add(container);

        render(akCrontab(options), container);

        return container.querySelector("ak-crontab")!;
    }

    it("renders an ak-crontab with the given value", async () => {
        const element = renderHelper({ value: "30 14 * * *" });
        await element.updateComplete;

        expect(text(element, "description")).toBe("At 14:30");
    });

    it("forwards compact as the compact attribute", async () => {
        const element = renderHelper({ value: "30 14 * * *", compact: true });
        await element.updateComplete;

        expect(element.hasAttribute("compact")).toBe(true);
        expect(part(element, "value")).toBeNull();
    });

    it("leaves the default value when none is given", async () => {
        const element = renderHelper({});
        await element.updateComplete;

        expect(element.hasAttribute("value")).toBe(false);
        expect(text(element, "description")).toBe("Every minute");
    });

    it("spreads remaining options onto the element", async () => {
        const element = renderHelper({ value: "30 14 * * *", class: "schedule" });
        await element.updateComplete;

        expect(element.classList.contains("schedule")).toBe(true);
    });
});

describe("ak-crontab: translation", () => {
    async function mountWithLanguage(lang: string): Promise<Crontab> {
        const host = document.body.appendChild(document.createElement("section"));
        host.lang = lang;
        mounted.add(host);

        const element = new Crontab();
        element.value = "*/5 * * * *";
        host.attachShadow({ mode: "open" }).append(element);
        await element.updateComplete;

        return element;
    }

    it("describes the schedule in the page's language", async () => {
        const element = await mountWithLanguage("fr-CA");

        expect(text(element, "description")).toBe("Toutes les 5 minutes");
    });

    it("marks the English description when the page's language has no translation", async () => {
        const element = await mountWithLanguage("lv-LV");

        expect(element.activeLanguageTag).toBe("en");
        expect(text(element, "description")).toBe("Every 5 minutes");
        expect(part(element, "description")?.lang).toBe("en");
    });

    it("falls through an unsupported element lang like tok to an outer supported language", async () => {
        const host = document.body.appendChild(document.createElement("section"));
        host.lang = "fr-CA";
        mounted.add(host);

        const element = new Crontab();
        element.lang = "tok";
        element.value = "*/5 * * * *";
        host.attachShadow({ mode: "open" }).append(element);
        await element.updateComplete;

        expect(element.activeLanguageTag).toBe("fr");
        expect(text(element, "description")).toBe("Toutes les 5 minutes");
        expect(part(element, "description")?.lang).toBe("fr");
    });
});
