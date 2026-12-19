import { writeToClipboard } from "#common/clipboard";

import { showMessage } from "#elements/messages/MessageContainer";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("#elements/messages/MessageContainer", () => ({ showMessage: vi.fn() }));

const FALLBACK = "Clipboard not available. Please copy the value manually.";

function lastWarning() {
    const warnings = vi
        .mocked(showMessage)
        .mock.calls.map(([message]) => message)
        .filter((message) => message.level === "warning");

    return warnings.at(-1);
}

describe("writeToClipboard fallback", () => {
    beforeEach(() => {
        vi.spyOn(navigator.clipboard, "write").mockRejectedValue(new Error("denied"));
    });

    afterEach(() => {
        vi.restoreAllMocks();
        vi.mocked(showMessage).mockClear();
    });

    it("shows a string value", async () => {
        await expect(writeToClipboard("plain-value")).resolves.toBe(false);

        expect(lastWarning()).toMatchObject({ message: "plain-value", description: FALLBACK });
    });

    it("shows the value of a promised blob", async () => {
        const data = Promise.resolve(new Blob(["token-key"], { type: "text/plain" }));

        await expect(writeToClipboard(data, "Token")).resolves.toBe(false);

        expect(lastWarning()).toMatchObject({ message: "token-key", description: FALLBACK });
    });

    it("shows the text of a clipboard item", async () => {
        const item = new ClipboardItem({
            "text/plain": new Blob(["item-value"], { type: "text/plain" }),
        });

        await expect(writeToClipboard(item)).resolves.toBe(false);

        expect(lastWarning()).toMatchObject({ message: "item-value", description: FALLBACK });
    });

    it("falls back to the hint when no text can be resolved", async () => {
        const item = new ClipboardItem({
            "image/png": new Blob([new Uint8Array([0])], { type: "image/png" }),
        });

        await expect(writeToClipboard(item)).resolves.toBe(false);

        expect(lastWarning()?.message).toBe(FALLBACK);
        expect(lastWarning()?.description).toBeUndefined();
    });
});
