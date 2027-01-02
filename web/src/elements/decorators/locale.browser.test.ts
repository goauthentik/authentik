import { localeCode } from "#elements/decorators/locale";

import { LocaleMatcher } from "@goauthentik/core/locale";

import { afterEach, describe, expect, it } from "vitest";

import { html, LitElement } from "lit";

const DemoLocales = ["en", "fr", "de"] as const;

type DemoLocale = (typeof DemoLocales)[number];

const DemoMatcher = new LocaleMatcher<DemoLocale>({
    supportedLocales: DemoLocales,
    sourceLocale: "en",
});

class IntlLocaleElement extends LitElement {
    declare public activeLanguageTag: Intl.UnicodeBCP47LocaleIdentifier;

    protected override render() {
        return html`<span>${this.activeLanguageTag}</span>`;
    }
}

localeCode()(IntlLocaleElement.prototype, "activeLanguageTag");

class MatchedLocaleElement extends LitElement {
    declare public activeLanguageTag: DemoLocale;

    protected override render() {
        return html`<span>${this.activeLanguageTag}</span>`;
    }
}

localeCode({ matcher: DemoMatcher })(MatchedLocaleElement.prototype, "activeLanguageTag");

if (!customElements.get("ak-test-intl-locale")) {
    customElements.define("ak-test-intl-locale", IntlLocaleElement);
}

if (!customElements.get("ak-test-matched-locale")) {
    customElements.define("ak-test-matched-locale", MatchedLocaleElement);
}

afterEach(() => {
    document.body.replaceChildren();
    document.documentElement.removeAttribute("lang");
});

describe("@localeCode()", () => {
    it("initializes to the fallback before connection without a field default", () => {
        const el = new IntlLocaleElement();

        expect(el.activeLanguageTag).toBe("en");
    });

    it("falls through unsupported Intl tags to outer ancestor lang attributes", async () => {
        const outer = document.createElement("div");
        outer.lang = "fr-CA";

        const el = new IntlLocaleElement();
        el.lang = "tlh";
        outer.append(el);
        document.body.append(outer);
        await el.updateComplete;

        expect(el.activeLanguageTag).toBe("fr-CA");
    });

    it("stops inheritance on explicit empty lang and resolves to fallback", async () => {
        const outer = document.createElement("div");
        outer.lang = "de";

        const el = new IntlLocaleElement();
        el.lang = "";
        outer.append(el);
        document.body.append(outer);
        await el.updateComplete;

        expect(el.activeLanguageTag).toBe("en");
    });
});

describe("@localeCode({ matcher })", () => {
    it("resolves against the matcher and skips unsupported tags like tok", async () => {
        const outer = document.createElement("div");
        outer.lang = "fr-CA";

        const el = new MatchedLocaleElement();
        el.lang = "tok";
        outer.append(el);
        document.body.append(outer);
        await el.updateComplete;

        expect(el.activeLanguageTag).toBe("fr");
    });

    it("falls back to matcher.sourceLocale when an explicit empty lang resets inheritance", async () => {
        const outer = document.createElement("div");
        outer.lang = "de";

        const el = new MatchedLocaleElement();
        el.lang = "";
        outer.append(el);
        document.body.append(outer);
        await el.updateComplete;

        expect(el.activeLanguageTag).toBe("en");
    });
});
