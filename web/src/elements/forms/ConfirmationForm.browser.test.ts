import "#elements/forms/ConfirmationForm";
import { EVENT_REFRESH } from "#common/constants";

import { modalInvoker } from "#elements/dialogs";
import { ConfirmationForm } from "#elements/forms/ConfirmationForm";
import { showAPIErrorMessage, showMessage } from "#elements/messages/MessageContainer";

import { afterEach, describe, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

import { html, render } from "lit";

vi.mock("#elements/messages/MessageContainer", async (importOriginal) => {
    const actual = await importOriginal<typeof import("#elements/messages/MessageContainer")>();

    return {
        ...actual,
        showMessage: vi.fn(),
        showAPIErrorMessage: vi.fn(() => Promise.resolve()),
        findMessageContainer: vi.fn(() => null),
    };
});

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();

    for (const dialog of document.querySelectorAll("dialog.ak-c-dialog")) {
        dialog.remove();
    }

    vi.mocked(showMessage).mockClear();
    vi.mocked(showAPIErrorMessage).mockClear();
});

function mountTrigger(props: Partial<ConfirmationForm>) {
    const container = document.createElement("div");
    container.id = "interface-root";
    containers.push(container);
    document.body.append(container);

    render(
        html`<button
            type="button"
            aria-haspopup="dialog"
            ${modalInvoker(ConfirmationForm, {
                headline: "Confirm action",
                body: html`<p>Proceed with action?</p>`,
                action: "Proceed",
                successMessage: "Action succeeded.",
                errorMessage: "Action failed",
                onConfirm: () => Promise.resolve(),
                ...props,
            })}
        >
            Open confirm
        </button>`,
        container,
    );

    return {
        container,
        trigger: container.querySelector("button")!,
    };
}

describe("ak-forms-confirm", () => {
    it("opens directly inside dialog without double-wrapping ak-modal and confirms", async () => {
        const onConfirm = vi.fn(() => Promise.resolve());
        const onRefresh = vi.fn();
        const { container, trigger } = mountTrigger({ onConfirm });

        container.addEventListener(EVENT_REFRESH, onRefresh);

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();

        expect(document.querySelectorAll("dialog.ak-c-dialog > ak-forms-confirm")).toHaveLength(1);
        expect(document.querySelectorAll("dialog.ak-c-dialog > ak-modal")).toHaveLength(0);

        await page.getByRole("button", { name: "Proceed" }).click();

        await vi.waitFor(() => {
            expect(onConfirm).toHaveBeenCalledTimes(1);

            expect(showMessage).toHaveBeenCalledWith(
                expect.objectContaining({ message: "Action succeeded." }),
            );

            expect(onRefresh).toHaveBeenCalledTimes(1);
        });

        await expect.element(dialog).not.toBeInTheDocument();
    });

    it("closes without invoking onConfirm when cancelled", async () => {
        const onConfirm = vi.fn(() => Promise.resolve());
        const { trigger } = mountTrigger({ onConfirm });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();
        await page.getByRole("button", { name: "Cancel" }).click();

        await expect.element(dialog).not.toBeInTheDocument();
        expect(onConfirm).not.toHaveBeenCalled();
    });

    it("shows a single error toast and stays open when onConfirm rejects", async () => {
        const onConfirm = vi.fn(() => Promise.reject(new Error("boom")));
        const { trigger } = mountTrigger({ onConfirm });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();
        await page.getByRole("button", { name: "Proceed" }).click();

        await vi.waitFor(() => {
            expect(showMessage).toHaveBeenCalledTimes(1);

            expect(showMessage).toHaveBeenCalledWith(
                expect.objectContaining({
                    message: "Action failed",
                    description: "boom",
                }),
            );
        });

        await expect.element(dialog).toBeVisible();
    });

    it("handles synchronous throws from onConfirm without unhandled errors", async () => {
        const onConfirm = vi.fn(() => {
            throw new TypeError("sync failure");
        });

        const { trigger } = mountTrigger({ onConfirm });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();
        await page.getByRole("button", { name: "Proceed" }).click();

        await vi.waitFor(() => {
            expect(showMessage).toHaveBeenCalledTimes(1);

            expect(showMessage).toHaveBeenCalledWith(
                expect.objectContaining({
                    message: "Action failed",
                    description: "sync failure",
                }),
            );
        });

        await expect.element(dialog).toBeVisible();
    });

    it("handles omitted successMessage and errorMessage cleanly", async () => {
        const onConfirm = vi
            .fn<() => Promise<void>>()
            .mockRejectedValueOnce(new Error("network down"))
            .mockResolvedValueOnce(undefined);

        const { trigger } = mountTrigger({
            onConfirm,
            successMessage: null,
            errorMessage: null,
        });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();
        await page.getByRole("button", { name: "Proceed" }).click();

        await vi.waitFor(() => {
            expect(showMessage).toHaveBeenCalledWith(
                expect.objectContaining({ message: "network down" }),
            );
        });

        vi.mocked(showMessage).mockClear();

        await page.getByRole("button", { name: "Proceed" }).click();
        await expect.element(dialog).not.toBeInTheDocument();
        expect(showMessage).not.toHaveBeenCalled();
    });

    it("catches sync and async errors from onOpen and reports them via showAPIErrorMessage", async () => {
        const openError = new Error("open failed");
        const onOpen = vi.fn(() => Promise.reject(openError));
        const { trigger } = mountTrigger({ onOpen });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();

        await vi.waitFor(() => {
            expect(showAPIErrorMessage).toHaveBeenCalledWith(openError);
        });
    });

    it("hides the confirm button when nonSubmittable is set", async () => {
        const { trigger } = mountTrigger({ nonSubmittable: true });

        trigger.click();

        const dialog = page.getByRole("dialog", { name: "Confirm action" });

        await expect.element(dialog).toBeVisible();
        await expect.element(page.getByRole("button", { name: "Proceed" })).not.toBeInTheDocument();
        await expect.element(page.getByRole("button", { name: "Cancel" })).toBeVisible();
    });
});
