import {
    findSupportedLocale,
    getBestMatchLocale,
    isTargetLanguageTag,
} from "#common/ui/locale/utils";

import { createLocaleMatcher, safeParseLocale } from "@goauthentik/core/locale";

import { describe, expect, it } from "vitest";

describe("safeParseLocale", () => {
    it("parses standard BCP 47 tags", () => {
        const locale = safeParseLocale("zh-Hant-TW");

        expect(locale?.language).toBe("zh");
        expect(locale?.script).toBe("Hant");
        expect(locale?.region).toBe("TW");
    });

    it("normalizes POSIX/Django underscore tags and whitespace", () => {
        const locale = safeParseLocale("  zh_Hans  ");

        expect(locale?.language).toBe("zh");
        expect(locale?.script).toBe("Hans");
        expect(locale?.baseName).toBe("zh-Hans");
    });

    it("returns null for empty or malformed tags", () => {
        expect(safeParseLocale("")).toBeNull();
        expect(safeParseLocale("   ")).toBeNull();
        expect(safeParseLocale("not a valid locale!!!")).toBeNull();
    });
});

describe("createLocaleMatcher", () => {
    const matcher = createLocaleMatcher({
        supportedLocales: [
            "en",
            "en-XA",
            "fr",
            "pt-BR",
            "pt-PT",
            "nb-NO",
            "zh-Hans",
            "zh-Hant",
        ] as const,
        sourceLocale: "en",
    });

    it("prefers exact canonical matches case-insensitively", () => {
        expect(matcher.match("en-XA")).toBe("en-XA");
        expect(matcher.match("en_xa")).toBe("en-XA");
        expect(matcher.match("pt-br")).toBe("pt-BR");
        expect(matcher.match("pt_PT")).toBe("pt-PT");
    });

    it("does not match pseudo-locale en-XA for regular English variants", () => {
        const pseudoFirst = createLocaleMatcher({
            supportedLocales: ["en-XA", "en"] as const,
            sourceLocale: "en",
        });

        expect(pseudoFirst.match("en-GB")).toBe("en");
        expect(pseudoFirst.match("en-US")).toBe("en");
        expect(pseudoFirst.match("en-XA")).toBe("en-XA");
    });

    it("resolves Chinese scripts from explicit scripts and regions", () => {
        expect(matcher.match("zh-TW")).toBe("zh-Hant");
        expect(matcher.match("zh-HK")).toBe("zh-Hant");
        expect(matcher.match("zh-MO")).toBe("zh-Hant");
        expect(matcher.match("zh_TW")).toBe("zh-Hant");
        expect(matcher.match("zh-CN")).toBe("zh-Hans");
        expect(matcher.match("zh-SG")).toBe("zh-Hans");
        expect(matcher.match("zh")).toBe("zh-Hans");
    });

    it("matches regional variants when available and falls back to base language", () => {
        expect(matcher.match("fr-CA")).toBe("fr");
        expect(matcher.match("pt-PT")).toBe("pt-PT");
        expect(matcher.match("pt-AO")).toBe("pt-BR");
    });

    it("resolves Norwegian aliases (`no`, `nn`) to `nb-NO`", () => {
        expect(matcher.match("no")).toBe("nb-NO");
        expect(matcher.match("no-NO")).toBe("nb-NO");
        expect(matcher.match("nn")).toBe("nb-NO");
        expect(matcher.match("nn-NO")).toBe("nb-NO");
    });

    it("returns null for unsupported or invalid tags and resolves to sourceLocale", () => {
        expect(matcher.match("xx-YY")).toBeNull();
        expect(matcher.match("!!!")).toBeNull();
        expect(matcher.find(["xx-YY", "fr-CA", "pt-PT"])).toBe("fr");
        expect(matcher.resolve(["xx-YY", ""])).toBe("en");
    });

    it("supports() checks exact membership", () => {
        expect(matcher.supports("zh-Hant")).toBe(true);
        expect(matcher.supports("zh-TW")).toBe(false);
    });
});

describe("authentik locale utils", () => {
    it("matches authentik catalog tags consistently", () => {
        expect(getBestMatchLocale("en-GB")).toBe("en");
        expect(getBestMatchLocale("en-XA")).toBe("en-XA");
        expect(getBestMatchLocale("fr-CA")).toBe("fr-FR");
        expect(getBestMatchLocale("de")).toBe("de-DE");
        expect(getBestMatchLocale("zh-TW")).toBe("zh-Hant");
        expect(getBestMatchLocale("zh_CN")).toBe("zh-Hans");
        expect(getBestMatchLocale("no")).toBe("nb-NO");
        expect(findSupportedLocale(["invalid!!!", "ja", "de-DE"])).toBe("ja-JP");
        expect(isTargetLanguageTag("de-DE")).toBe(true);
        expect(isTargetLanguageTag("de")).toBe(false);
    });
});
