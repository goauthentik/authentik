import { SourceLanguageTag } from "#common/ui/locale/definitions";

import { localeCode } from "#elements/decorators/locale";

import {
    getBrowserLanguages,
    getInheritedLanguage,
    resolveElementLanguage,
} from "@goauthentik/core/locale/browser";

import { afterEach, describe, expect, it } from "vitest";

import { html, LitElement } from "lit";

class LocaleHostElement extends LitElement {
    declare public activeLanguageTag: string;

    public override render() {
        return html`<span part="locale">${this.activeLanguageTag}</span>`;
    }
}

localeCode()(LocaleHostElement.prototype, "activeLanguageTag");

customElements.define("ak-test-locale-host", LocaleHostElement);

class ExtendedLocaleHostElement extends LocaleHostElement {}

customElements.define("ak-test-extended-locale-host", ExtendedLocaleHostElement);

class ShadowWrapperElement extends LitElement {
    public innerHost: LocaleHostElement | null = null;

    public override render() {
        return html`<ak-test-locale-host></ak-test-locale-host>`;
    }

    public override firstUpdated(): void {
        this.innerHost = this.renderRoot.querySelector("ak-test-locale-host");
    }
}

customElements.define("ak-test-locale-shadow-wrapper", ShadowWrapperElement);

const mounted = new Set<HTMLElement>();
let originalDocumentLang: string | null = null;

function track<T extends HTMLElement>(element: T): T {
    mounted.add(element);

    return element;
}

afterEach(() => {
    for (const element of mounted) {
        element.remove();
    }

    mounted.clear();

    if (originalDocumentLang === null) {
        document.documentElement.removeAttribute("lang");
    } else {
        document.documentElement.setAttribute("lang", originalDocumentLang);
    }

    originalDocumentLang = null;
});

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

describe("getInheritedLanguage", () => {
    it("reads the nearest ancestor lang attribute", () => {
        setDocumentLang("en-GB");

        const section = track(document.createElement("section"));
        section.setAttribute("lang", "ja-JP");
        const child = document.createElement("div");
        section.append(child);
        document.body.append(section);

        expect(getInheritedLanguage(child)).toBe("ja-JP");
        expect(getInheritedLanguage(section)).toBe("ja-JP");
    });

    it("crosses shadow DOM boundaries to find an outer lang attribute", async () => {
        setDocumentLang("en-GB");

        const section = track(document.createElement("section"));
        section.setAttribute("lang", "fr-CA");
        const wrapper = new ShadowWrapperElement();
        section.append(wrapper);
        document.body.append(section);
        await wrapper.updateComplete;

        expect(wrapper.innerHost).not.toBeNull();
        expect(getInheritedLanguage(wrapper.innerHost)).toBe("fr-CA");
    });

    it("returns empty string for an explicit lang='' declaration instead of walking past it", () => {
        setDocumentLang("de-DE");

        const container = track(document.createElement("div"));
        container.setAttribute("lang", "");
        const child = document.createElement("span");
        container.append(child);
        document.body.append(container);

        expect(getInheritedLanguage(child)).toBe("");
    });

    it("returns null when no lang attribute exists in the ancestor chain", () => {
        setDocumentLang(null);

        const div = track(document.createElement("div"));
        document.body.append(div);

        expect(getInheritedLanguage(div)).toBeNull();
    });

    it("does not mistake a detached anchor element's host property for a ShadowRoot", () => {
        const anchor = document.createElement("a");
        anchor.href = "https://example.com/path";

        expect(getInheritedLanguage(anchor)).toBeNull();
    });
});

describe("resolveElementLanguage", () => {
    it("stops inheritance on explicit empty lang='' and returns fallback instead of browser prefs", () => {
        setDocumentLang("de-DE");

        const div = track(document.createElement("div"));
        div.setAttribute("lang", "");
        document.body.append(div);

        expect(resolveElementLanguage(div, "en")).toBe("en");
    });

    it("falls back to browser preferences when no lang attribute is present", () => {
        setDocumentLang(null);

        const div = track(document.createElement("div"));
        document.body.append(div);

        const browserLanguages = getBrowserLanguages(document);
        expect(browserLanguages.length).toBeGreaterThan(0);
        expect(resolveElementLanguage(div, "en")).toBeTruthy();
    });

    it("skips malformed non-empty lang values and falls back cleanly", () => {
        setDocumentLang("not a valid locale!!!");

        const div = track(document.createElement("div"));
        document.body.append(div);

        expect(resolveElementLanguage(div, "en")).not.toBe("not a valid locale!!!");
    });
});

describe("@localeCode", () => {
    it("retains its default value before connecting and never writes back to HTMLElement.lang", async () => {
        setDocumentLang("fr-FR");

        const element = new LocaleHostElement();
        expect(element.activeLanguageTag).toBe(SourceLanguageTag);

        track(element);
        document.body.append(element);
        await element.updateComplete;

        expect(element.activeLanguageTag).toBe("fr-FR");
        expect(element.hasAttribute("lang")).toBe(false);
        expect(element.lang).toBe("");
    });

    it("updates when reconnected under a different lang subtree", async () => {
        setDocumentLang("en-GB");

        const german = track(document.createElement("section"));
        german.setAttribute("lang", "de-DE");
        const japanese = track(document.createElement("section"));
        japanese.setAttribute("lang", "ja-JP");
        document.body.append(german, japanese);

        const element = new LocaleHostElement();
        german.append(element);
        await element.updateComplete;
        expect(element.activeLanguageTag).toBe("de-DE");

        japanese.append(element);
        await element.updateComplete;
        expect(element.activeLanguageTag).toBe("ja-JP");
    });

    it("resolves inherited lang across shadow roots and on subclasses", async () => {
        setDocumentLang("en-GB");

        const section = track(document.createElement("section"));
        section.setAttribute("lang", "zh-TW");

        const wrapper = new ShadowWrapperElement();
        const extended = new ExtendedLocaleHostElement();
        section.append(wrapper, extended);
        document.body.append(section);

        await wrapper.updateComplete;
        await wrapper.innerHost!.updateComplete;
        await extended.updateComplete;

        expect(wrapper.innerHost!.activeLanguageTag).toBe("zh-TW");
        expect(extended.activeLanguageTag).toBe("zh-TW");
    });

    it("honors explicit empty lang='' by resolving to fallback", async () => {
        setDocumentLang("de-DE");

        const element = track(new LocaleHostElement());
        element.setAttribute("lang", "");
        document.body.append(element);
        await element.updateComplete;

        expect(element.activeLanguageTag).toBe(SourceLanguageTag);
    });
});
