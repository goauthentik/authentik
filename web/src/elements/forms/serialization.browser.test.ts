import { dateTimeLocal } from "#common/temporal";

import { serializeForm } from "#elements/forms/serialization";

import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { cdp } from "vitest/browser";

import type { LitElement } from "lit";

function serializeDate(value: string, type: "datetime-local" | "text"): Date | undefined {
    const container = document.createElement("div");
    const input = document.createElement("input");
    input.name = "expires";
    input.type = type;
    input.dataset.type = "datetime-local";
    input.value = value;
    container.append(input);

    const field = Object.assign(container, { requestUpdate: () => {} });

    return serializeForm<{ expires?: Date }>([field as unknown as LitElement]).expires;
}

describe("datetime-local form serialization", () => {
    beforeAll(async () => {
        // Reproduce the non-UTC browser even when the CI runner uses UTC.
        await cdp().send("Emulation.setTimezoneOverride", { timezoneId: "America/Los_Angeles" });
    });

    afterAll(async () => {
        await cdp().send("Emulation.setTimezoneOverride", { timezoneId: "" });
    });

    it.each(["datetime-local", "text"] as const)(
        "preserves the selected local instant across seasons (%s)",
        (type) => {
            vi.useFakeTimers();

            try {
                vi.setSystemTime(new Date(2026, 0, 15));
                const selected = new Date(2026, 6, 15, 10, 30);
                expect(selected.toISOString()).toBe("2026-07-15T17:30:00.000Z");
                expect(serializeDate("2026-07-15T10:30", type)).toEqual(selected);
                expect(dateTimeLocal(selected)).toBe("2026-07-15T10:30");
                expect(serializeDate(dateTimeLocal(selected), type)).toEqual(selected);
            } finally {
                vi.useRealTimers();
            }
        },
    );

    it.each(["datetime-local", "text"] as const)(
        "keeps the same winter expiry when saved repeatedly (%s)",
        (type) => {
            const selected = new Date("2026-01-15T18:30:00Z");
            expect(dateTimeLocal(selected)).toBe("2026-01-15T10:30");
            const saved = serializeDate(dateTimeLocal(selected), type);
            expect(saved).toEqual(selected);
            expect(serializeDate(dateTimeLocal(saved), type)).toEqual(selected);
        },
    );

    it.each(["datetime-local", "text"] as const)("omits an empty value (%s)", (type) => {
        expect(serializeDate("", type)).toBeUndefined();
    });
});
