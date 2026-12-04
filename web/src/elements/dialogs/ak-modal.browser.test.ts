import "#elements/dialogs/ak-modal";

import { afterEach, expect, it } from "vitest";

afterEach(() => {
    document.body.replaceChildren();
});

function openModal() {
    const dialog = document.createElement("dialog");
    const modal = document.createElement("ak-modal");
    const input = document.createElement("input");

    modal.append(input);
    dialog.append(modal);
    document.body.append(dialog);

    return { dialog, input };
}

// Closing starts by fading the dialog out; it closes once that transition ends.
const closing = (dialog: HTMLDialogElement) => !dialog.classList.contains("ak-c-dialog--m-fade-in");

// The browser fires "click" on the nearest element containing both the press and the release.
function pressAndRelease(pressed: Element, released: Element) {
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
