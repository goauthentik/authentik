import { pluckErrorDetail } from "#common/errors/network";

import { describe, expect, it } from "vitest";

describe("pluckErrorDetail", () => {
    it("returns a single non-field error", () => {
        expect(pluckErrorDetail({ nonFieldErrors: ["Passwords do not match."] })).toBe(
            "Passwords do not match.",
        );
    });

    it("joins multiple non-field errors", () => {
        expect(pluckErrorDetail({ non_field_errors: ["First.", "Second."] })).toBe(
            "First., Second.",
        );
    });

    it("falls back when the list holds no strings", () => {
        expect(pluckErrorDetail({ nonFieldErrors: [] }, "Fallback")).toBe("Fallback");
        expect(pluckErrorDetail({ nonFieldErrors: ["", 42] }, "Fallback")).toBe("Fallback");
    });
});
