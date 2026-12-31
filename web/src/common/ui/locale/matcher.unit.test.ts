import { getBestMatchLocale } from "#common/ui/locale/utils";

import { describe, expect, it } from "vitest";

describe("getBestMatchLocale", () => {
    it.each([
        ["en-GB", "en"],
        ["fr-CA", "fr-FR"],
        ["no", "nb-NO"],
        ["zh-TW", "zh-Hant"],
        ["zh_CN", "zh-Hans"],
        ["xx-YY", null],
    ])("matches a visitor's %s preference to %s", (preferred, expected) => {
        expect(getBestMatchLocale(preferred)).toBe(expected);
    });
});
