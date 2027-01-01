import "#elements/dialogs/ak-modal";
import { EVENT_REFRESH } from "#common/constants";

import { renderModal } from "#elements/dialogs/ak-modal";

import { afterEach, expect, it, vi } from "vitest";

import { html, LitElement } from "lit";

class TestModalInterfaceRoot extends LitElement {
    protected override createRenderRoot(): HTMLElement {
        return this;
    }
}

customElements.define("test-modal-interface-root", TestModalInterfaceRoot);

function mountInterfaceRoot(): HTMLElement {
    const root = document.createElement("test-modal-interface-root");
    root.id = "interface-root";
    document.body.append(root);

    return root;
}

afterEach(() => {
    document.body.replaceChildren();
});

function openModal(): { dialog: HTMLDialogElement; input: HTMLInputElement } {
    const dialog = document.createElement("dialog");
    const modal = document.createElement("ak-modal");
    const input = document.createElement("input");

    modal.append(input);
    dialog.append(modal);
    document.body.append(dialog);

    return { dialog, input };
}

// Closing starts by fading the dialog out; it closes once that transition ends.
const closing = (dialog: HTMLDialogElement): boolean =>
    !dialog.classList.contains("ak-c-dialog--m-fade-in");

// The browser fires "click" on the nearest element containing both the press and the release.
function pressAndRelease(pressed: Element, released: Element): void {
    pressed.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, composed: true }));
    released.dispatchEvent(new MouseEvent("click", { bubbles: true, composed: true }));
}

it("stays open when a press inside is released over the backdrop", () => {
    const { dialog, input } = openModal();

    expect(closing(dialog)).toBe(false);

    pressAndRelease(input, dialog);

    expect(closing(dialog)).toBe(false);
});

it("closes when the backdrop is clicked", () => {
    const { dialog } = openModal();

    pressAndRelease(dialog, dialog);

    expect(closing(dialog)).toBe(true);
});

it.each(["none", "closerequest"] as const)(
    "stays open on submit when closedBy is %s and dispatches ak-refresh on close",
    async (closedBy) => {
        const root = mountInterfaceRoot();
        const invoker = document.createElement("button");
        root.append(invoker);

        const onRefresh = vi.fn();
        invoker.addEventListener(EVENT_REFRESH, onRefresh);

        const dialogClosed = renderModal(html`<p>Content</p>`, {
            invokerElement: invoker,
            closedBy,
        });

        const dialog = document.querySelector<HTMLDialogElement>("dialog.ak-c-dialog")!;
        const modal = dialog.querySelector("ak-modal")!;

        modal.dispatchEvent(new SubmitEvent("submit", { bubbles: true, composed: true }));

        expect(closing(dialog)).toBe(false);
        expect(dialog.open).toBe(true);
        expect(dialog.returnValue).toBe("submitted");

        modal.close("close");
        dialog.dispatchEvent(new TransitionEvent("transitionend"));

        await dialogClosed;

        expect(onRefresh).toHaveBeenCalledTimes(1);
    },
);

it("does not dispatch ak-refresh when closed without submitting", async () => {
    const root = mountInterfaceRoot();
    const invoker = document.createElement("button");
    root.append(invoker);

    const onRefresh = vi.fn();
    invoker.addEventListener(EVENT_REFRESH, onRefresh);

    const dialogClosed = renderModal(html`<p>Content</p>`, {
        invokerElement: invoker,
        closedBy: "closerequest",
    });

    const dialog = document.querySelector<HTMLDialogElement>("dialog.ak-c-dialog")!;
    const modal = dialog.querySelector("ak-modal")!;

    modal.close("close");
    dialog.dispatchEvent(new TransitionEvent("transitionend"));

    await dialogClosed;

    expect(onRefresh).not.toHaveBeenCalled();
});
