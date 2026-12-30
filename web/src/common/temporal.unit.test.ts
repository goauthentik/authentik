import { dateTimeLocal, parseDateTimeLocal } from "#common/temporal";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// America/Denver observes daylight saving time: UTC-7 in winter, UTC-6 in summer.
const TIME_ZONE = "America/Denver";

// The old helpers used the UTC offset of "now", so the result depended on the season the
// test ran in. Run every case with "now" pinned to each season.
describe.each([
    ["winter", "2026-01-10T12:00:00Z"],
    ["summer", "2026-07-10T12:00:00Z"],
])("datetime-local helpers, now in %s", (_season, now) => {
    beforeEach(() => {
        vi.stubEnv("TZ", TIME_ZONE);
        vi.useFakeTimers({ now: new Date(now), toFake: ["Date"] });
    });

    afterEach(() => {
        vi.useRealTimers();
        vi.unstubAllEnvs();
    });

    it.each([
        ["2026-01-15T10:30", "2026-01-15T17:30:00.000Z"],
        ["2026-07-15T10:30", "2026-07-15T16:30:00.000Z"],
        ["2026-01-15T10:30:45", "2026-01-15T17:30:45.000Z"],
        // Skipped by the spring-forward change: resolves to the next valid time.
        ["2026-03-08T02:30", "2026-03-08T09:30:00.000Z"],
        // Repeated by the fall-back change: resolves to the earlier occurrence.
        ["2026-11-01T01:30", "2026-11-01T07:30:00.000Z"],
    ])("parses %s as local time", (value, expected) => {
        expect(parseDateTimeLocal(value)?.toISOString()).toBe(expected);
    });

    it.each(["", "not a date"])("returns undefined for %j", (value) => {
        expect(parseDateTimeLocal(value)).toBeUndefined();
    });

    it.each([
        ["2026-01-15T17:30:00.000Z", "2026-01-15T10:30"],
        ["2026-07-15T16:30:00.000Z", "2026-07-15T10:30"],
        ["2026-03-08T09:30:00.000Z", "2026-03-08T03:30"],
    ])("renders %s as local wall-clock time", (iso, expected) => {
        expect(dateTimeLocal(new Date(iso))).toBe(expected);
    });

    it("renders an invalid date as an empty value", () => {
        expect(dateTimeLocal(new Date(Number.NaN))).toBe("");
    });

    it.each(["2026-01-15T10:30", "2026-07-15T10:30", "2026-03-08T01:30", "2026-11-01T03:30"])(
        "submits the same instant when %s is rendered and saved again",
        (value) => {
            const submitted = parseDateTimeLocal(value)!;

            expect(dateTimeLocal(submitted)).toBe(value);

            expect(parseDateTimeLocal(dateTimeLocal(submitted))?.getTime()).toBe(
                submitted.getTime(),
            );
        },
    );
});
