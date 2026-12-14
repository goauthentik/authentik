import "#elements/ak-progress";
import { akProgress, type Progress } from "#elements/ak-progress";

import { afterEach, describe, expect, it } from "vitest";

import { html, render, TemplateResult } from "lit";

// The minimal tokens needed to observe the `size` attribute.
const tokens = [
    "--ak-c-progress__bar--Height: 16px",
    "--ak-c-progress--m-sm__bar--Height: 8px",
    "--ak-c-progress--m-lg__bar--Height: 24px",
].join(";");

async function mount(template: TemplateResult): Promise<Progress> {
    const host = document.createElement("div");
    host.setAttribute("style", tokens);
    document.body.append(host);
    render(template, host);

    const progress = host.querySelector("ak-progress")!;
    await progress.updateComplete;

    return progress;
}

const part = (progress: Progress, name: string) =>
    progress.shadowRoot!.querySelector<HTMLElement>(`[part="${name}"]`);

const width = (progress: Progress) => part(progress, "indicator")!.style.width;

const measure = (progress: Progress) =>
    progress.shadowRoot!.querySelector(".measure, [part='measure']")?.textContent?.trim();

afterEach(() => {
    document.body.innerHTML = "";
});

describe("ak-progress percentage", () => {
    it.each([
        [{ value: 25 }, "25%"],
        [{ value: -10 }, "0%"],
        [{ value: 250 }, "100%"],
        [{ min: 50, max: 150, value: 100 }, "50%"],
        [{ min: 10, max: 10, value: 10 }, "100%"],
        [{ min: 10, max: 10, value: 5 }, "0%"],
    ])("renders %o as an indicator width of %s", async (options, expected) => {
        const progress = await mount(akProgress(options));

        expect(width(progress)).toBe(expected);
    });

    it("does not set a width when indeterminate", async () => {
        const progress = await mount(akProgress({ variant: "indeterminate", value: 50 }));

        expect(width(progress)).toBe("");
    });
});

describe("ak-progress variants", () => {
    it.each(["top", "outside"] as const)("shows the measure in the status for %s", async (v) => {
        const progress = await mount(akProgress({ variant: v, value: 45 }));

        expect(part(progress, "status")!.textContent?.trim()).toBe("45%");
    });

    it("shows the measure inside the indicator for inside", async () => {
        const progress = await mount(akProgress({ variant: "inside", value: 45 }));

        expect(part(progress, "indicator")!.textContent?.trim()).toBe("45%");
    });

    it("renders no status for none", async () => {
        const progress = await mount(akProgress({ variant: "none", value: 45 }));

        expect(part(progress, "status")).toBeNull();
        expect(measure(progress)).toBeUndefined();
    });

    it("uses displayValue to format the measure", async () => {
        const progress = await mount(
            akProgress({ value: 3, max: 4, displayValue: (value) => `${value} of 4` }),
        );

        expect(measure(progress)).toBe("3 of 4");
    });
});

describe("ak-progress slots", () => {
    it("renders a label part only when a label is slotted", async () => {
        const bare = await mount(akProgress({ value: 10 }));
        expect(part(bare, "label")).toBeNull();

        document.body.innerHTML = "";
        const labelled = await mount(akProgress({ value: 10, label: "Uploading" }));
        expect(part(labelled, "label")).not.toBeNull();
    });

    it("replaces the measure with slotted status content", async () => {
        const progress = await mount(
            html`<ak-progress value="10"><span slot="status">Ten</span></ak-progress>`,
        );

        expect(measure(progress)).toBe("");
        expect(part(progress, "status")!.querySelector('slot[name="status"]')).not.toBeNull();
    });
});

describe("ak-progress one-way", () => {
    it("ignores decreases when one-way is set", async () => {
        const progress = await mount(html`<ak-progress one-way value="50"></ak-progress>`);
        progress.value = 30;
        await progress.updateComplete;

        expect(progress.value).toBe(50);
        expect(width(progress)).toBe("50%");

        progress.value = 70;
        await progress.updateComplete;
        expect(width(progress)).toBe("70%");
    });

    it("allows decreases without one-way", async () => {
        const progress = await mount(akProgress({ value: 50 }));
        progress.value = 30;
        await progress.updateComplete;

        expect(width(progress)).toBe("30%");
    });

    it("reset() returns a one-way bar to its minimum", async () => {
        const progress = await mount(akProgress({ oneWay: true, min: 10, value: 50 }));
        progress.reset();
        await progress.updateComplete;

        expect(progress.value).toBe(10);
        expect(width(progress)).toBe("0%");
    });
});

describe("ak-progress attributes", () => {
    it("reflects variant, severity, and size properties to attributes", async () => {
        const progress = await mount(akProgress({ value: 10 }));
        progress.variant = "inside";
        progress.severity = "danger";
        progress.size = "lg";
        await progress.updateComplete;

        expect(progress.getAttribute("variant")).toBe("inside");
        expect(progress.getAttribute("severity")).toBe("danger");
        expect(progress.getAttribute("size")).toBe("lg");
    });

    it("does not add a size attribute by default", async () => {
        const progress = await mount(akProgress({ value: 10 }));

        expect(progress.hasAttribute("size")).toBe(false);
    });

    it.each([
        [undefined, "16px"],
        ["sm", "8px"],
        ["lg", "24px"],
    ] as const)("sizes the bar for size=%s at %s", async (size, height) => {
        const progress = await mount(akProgress({ value: 10, size }));
        const value = getComputedStyle(progress).getPropertyValue("--ak-c-progress__bar--Height");

        expect(value.trim()).toBe(height);
    });
});
