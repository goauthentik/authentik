import "../ak-crontab";
import { akCrontab, Crontab } from "../ak-crontab";

import { decodeCrontab, decodeCrontabResult } from "#elements/Crontab/decode";
import { createCronstrueLocaleLoader } from "#elements/Crontab/locale/definitions";

import { afterEach, describe, expect, it, vi } from "vitest";

import { html, LitElement, render } from "lit";

class CrontabShadowHost extends LitElement {
    public override render() {
        return html`<ak-crontab value="*/5 * * * *"></ak-crontab>`;
    }
}

customElements.define("ak-test-crontab-shadow-host", CrontabShadowHost);

const mounted = new Set<HTMLElement>();
let originalDocumentLang: string | null = null;

interface MountInit {
    value?: string | null;
    compact?: boolean;
    lang?: string | null;
    parentLang?: string | null;
}

function setDocumentLang(lang: string | null): void {
    if (originalDocumentLang === null) {
        originalDocumentLang = document.documentElement.getAttribute("lang");
    }

    if (lang === null) {
        document.documentElement.removeAttribute("lang");
    } else {
        document.documentElement.setAttribute("lang", lang);
    }
}

async function mount(init: MountInit = {}): Promise<Crontab> {
    const container = document.body.appendChild(document.createElement("div"));
    mounted.add(container);

    if (init.parentLang !== undefined && init.parentLang !== null) {
        container.setAttribute("lang", init.parentLang);
    }

    const element = new Crontab();

    if (init.value !== undefined && init.value !== null) {
        element.setAttribute("value", init.value);
    }

    if (init.lang !== undefined && init.lang !== null) {
        element.setAttribute("lang", init.lang);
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

    if (originalDocumentLang !== null) {
        document.documentElement.setAttribute("lang", originalDocumentLang);
        originalDocumentLang = null;
    } else {
        document.documentElement.removeAttribute("lang");
    }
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

describe("ak-crontab: standalone localization", () => {
    it("resolves document, element, and ancestor lang attributes without LocaleContext", async () => {
        setDocumentLang("en-GB");

        const en = await mount({ value: "*/5 * * * *" });
        const de = await mount({ value: "*/5 * * * *", lang: "de-DE" });
        const ja = await mount({ value: "*/5 * * * *", parentLang: "ja-JP" });

        expect(text(en, "description")).toBe("Every 5 minutes");
        expect(text(de, "description")).toBe("Alle 5 Minuten");
        expect(text(ja, "description")).toBe("5 分ごと");
    });

    it("resolves regional variants and Chinese scripts via its own Cronstrue registry", async () => {
        const frCA = await mount({ value: "*/5 * * * *", lang: "fr-CA" });
        const zhTW = await mount({ value: "*/5 * * * *", lang: "zh-TW" });
        const zhCN = await mount({ value: "*/5 * * * *", lang: "zh-CN" });

        expect(text(frCA, "description")).toBe("Toutes les 5 minutes");
        expect(text(zhTW, "description")).toBe("每 5 分鐘");
        expect(text(zhCN, "description")).toBe("每隔 5 分钟");
    });

    it("crosses shadow boundaries to inherit ancestor lang", async () => {
        const section = document.body.appendChild(document.createElement("section"));
        section.setAttribute("lang", "de-DE");
        mounted.add(section);

        const host = new CrontabShadowHost();
        section.append(host);
        await host.updateComplete;

        const inner = host.renderRoot.querySelector<Crontab>("ak-crontab")!;
        await inner.updateComplete;

        expect(text(inner, "description")).toBe("Alle 5 Minuten");
    });

    it("stops ancestor inheritance on explicit lang='' and falls back to English", async () => {
        setDocumentLang("de-DE");

        const element = await mount({ value: "*/5 * * * *", lang: "" });

        expect(text(element, "description")).toBe("Every 5 minutes");
    });

    it("marks fallback English text with lang='en' when the requested locale has no Cronstrue translation", async () => {
        const element = await mount({ value: "*/5 * * * *", lang: "lv-LV" });

        expect(text(element, "description")).toBe("Every 5 minutes");
        expect(part(element, "description")?.getAttribute("lang")).toBe("en");
    });

    it("updates its language when reconnected under a different lang subtree", async () => {
        const german = document.body.appendChild(document.createElement("section"));
        german.setAttribute("lang", "de-DE");
        const french = document.body.appendChild(document.createElement("section"));
        french.setAttribute("lang", "fr-FR");
        mounted.add(german);
        mounted.add(french);

        const element = new Crontab();
        element.value = "*/5 * * * *";

        german.append(element);
        await element.updateComplete;
        expect(text(element, "description")).toBe("Alle 5 Minuten");

        french.append(element);
        await element.updateComplete;
        expect(text(element, "description")).toBe("Toutes les 5 minutes");
    });

    it("separates parse errors from presentation while supporting custom standalone fallbacks", () => {
        expect(decodeCrontabResult("nope", "en")).toEqual({
            ok: false,
            reason: "invalid-cron",
        });

        expect(decodeCrontab("nope", "en", () => "Invalid schedule")).toBe("Invalid schedule");
    });

    it("deduplicates concurrent loads and retries after a rejected import", async () => {
        let shouldFail = true;

        const importMock = vi.fn(async () => {
            if (shouldFail) {
                throw new Error("network failure");
            }
        });

        const loader = createCronstrueLocaleLoader(
            {
                en: null,
                de: ["de", importMock],
            } as const,
            "en",
        );

        const firstA = loader.load("de-DE");
        const firstB = loader.load("de-AT");

        expect(firstA).toBe(firstB);
        expect(importMock).toHaveBeenCalledTimes(1);

        await expect(firstA).rejects.toThrow("network failure");
        expect(loader.isReady("de-DE")).toBe(false);

        shouldFail = false;
        const retry = loader.load("de-DE");
        expect(retry).not.toBeNull();
        await retry;

        expect(importMock).toHaveBeenCalledTimes(2);
        expect(loader.isReady("de-DE")).toBe(true);
        expect(loader.load("de-DE")).toBeNull();
    });
});
