import { dateTimeLocal } from "#common/temporal";
import { serializeForm } from "#elements/forms/serialization";

import type { LitElement } from "lit";
import { describe, expect, it, vi } from "vitest";

describe("datetime-local form serialization", () => {
    it.each(["2026-01-15T10:30", "2026-07-15T10:30"])(
        "preserves the local instant %s for native and fallback inputs",
        (value) => {
            for (const type of ["datetime-local", "text"]) {
                const wrapper = document.createElement("div");
                const input = document.createElement("input");
                input.type = type;
                input.dataset.type = "datetime-local";
                input.name = "expires";
                input.value = value;
                wrapper.append(input);
                const field = Object.assign(wrapper, { requestUpdate: vi.fn() });
                const result = serializeForm<{ expires: Date }>([
                    field as unknown as LitElement,
                ]);
                expect(result.expires).toEqual(new Date(value));
                expect(dateTimeLocal(result.expires)).toBe(value);
            }
        },
    );

    it("does not serialize an empty expiry as an invalid Date", () => {
        const wrapper = document.createElement("div");
        const input = document.createElement("input");
        input.type = "datetime-local";
        input.name = "expires";
        wrapper.append(input);
        const field = Object.assign(wrapper, { requestUpdate: vi.fn() });
        expect(
            serializeForm([field as unknown as LitElement]).expires,
        ).toBeUndefined();
    });
});
