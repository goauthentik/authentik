import { formatElapsedTime } from "#common/temporal";
import { compareLocalized } from "#common/ui/locale/format";

import { describe, expect, it } from "vitest";

const NOW = new Date("2026-06-15T12:00:00.000Z");
const HOUR = 60 * 60 * 1000;

describe("formatElapsedTime", () => {
    it("formats elapsed time in English", () => {
        expect(formatElapsedTime(new Date(NOW.getTime() - 2 * HOUR), NOW, "en")).toBe(
            "2 hours ago",
        );

        expect(formatElapsedTime(new Date(NOW.getTime() + 3 * HOUR), NOW, "en")).toBe("in 3 hours");
    });

    it("respects explicit non-English locales instead of the invalid 'default' tag", () => {
        const twoHoursAgo = new Date(NOW.getTime() - 2 * HOUR);

        expect(formatElapsedTime(twoHoursAgo, NOW, "de-DE")).toBe("vor 2 Stunden");
        expect(formatElapsedTime(twoHoursAgo, NOW, "fr-FR")).toBe("il y a 2 heures");
        expect(formatElapsedTime(twoHoursAgo, NOW, "ja-JP")).toBe("2 時間前");
    });
});

describe("compareLocalized", () => {
    it("sorts strings according to the requested locale collation rules", () => {
        // In Swedish, 'ö' sorts after 'z'; in German, 'ö' sorts near 'o' (before 'z').
        expect(compareLocalized("ö", "z", undefined, "sv-SE")).toBeGreaterThan(0);
        expect(compareLocalized("ö", "z", undefined, "de-DE")).toBeLessThan(0);
    });
});
