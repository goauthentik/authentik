import "#elements/locale/ak-locale-select";
import { expect, it, onTestFinished, vi } from "vitest";
import { page } from "vitest/browser";

it("names the language select rather than its decorative label", async () => {
    const element = document.createElement("ak-locale-select");
    vi.spyOn(element, "can").mockReturnValue(false);
    onTestFinished(() => element.remove());
    document.body.append(element);
    await element.updateComplete;

    expect(element.renderRoot.querySelector("label")!.hasAttribute("aria-label")).toBe(false);
    await expect.element(page.getByRole("combobox", { name: "Select language" })).toBeVisible();
});
