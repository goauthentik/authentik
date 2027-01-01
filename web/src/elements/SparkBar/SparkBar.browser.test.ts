import "#styles/if/authenticated/index.global.css";
import "#elements/ak-spark-bar";
import { akSparkBar, type SparkBar, sparkColors, type SparkBarProps } from "#elements/ak-spark-bar";

import { afterEach, describe, expect, it, vi } from "vitest";

import { html, render } from "lit";

const mounted = new Set<HTMLElement>();

async function mountTemplate(template: unknown): Promise<SparkBar> {
    const container = document.body.appendChild(document.createElement("div"));
    mounted.add(container);
    render(template, container);

    const spark = container.querySelector("ak-spark-bar")!;
    await spark.updateComplete;

    return spark;
}

const mount = (props: SparkBarProps) => mountTemplate(akSparkBar(props));

const chart = (spark: SparkBar) => spark.renderRoot.querySelector<HTMLElement>('[part="chart"]')!;

const bars = (spark: SparkBar) => [
    ...spark.renderRoot.querySelectorAll<HTMLElement>('[part="bar"]'),
];

const heights = (spark: SparkBar) => bars(spark).map((bar) => bar.style.height);

const barColor = (spark: SparkBar) => getComputedStyle(bars(spark)[0]).backgroundColor;

afterEach(() => {
    mounted.forEach((container) => container.remove());
    mounted.clear();
    document.documentElement.removeAttribute("data-theme");
});

describe("ak-spark-bar values", () => {
    it("scales each bar against the largest value", async () => {
        expect(heights(await mount({ values: [5, 10, 0] }))).toEqual(["50%", "100%", "0%"]);
    });

    it("scales a series whose values are all below one", async () => {
        expect(heights(await mount({ values: [0.25, 0.5] }))).toEqual(["50%", "100%"]);
    });

    it("draws negative and non-finite values as zero without disturbing the rest", async () => {
        const spark = await mount({ values: [-5, NaN, Infinity, 10] });

        expect(heights(spark)).toEqual(["0%", "0%", "0%", "100%"]);
    });

    it("keeps an all-zero series visible as a baseline", async () => {
        const spark = await mount({ values: [0, 0] });

        expect(bars(spark).map((bar) => bar.offsetHeight)).toEqual([2, 2]);
    });

    it("renders no bars when there are no values", async () => {
        expect(bars(await mountTemplate(html`<ak-spark-bar></ak-spark-bar>`))).toHaveLength(0);
    });

    it("redraws when given a new array", async () => {
        const spark = await mount({ values: [1, 2] });
        spark.values = [4, 1, 2];
        await spark.updateComplete;

        expect(heights(spark)).toEqual(["100%", "25%", "50%"]);
    });

    it("shows each value on hover", async () => {
        const spark = await mount({ values: [3, 7] });

        expect(bars(spark).map((bar) => bar.title)).toEqual(["3", "7"]);
    });
});

describe("ak-spark-bar accessibility", () => {
    it("is hidden from assistive technology without a label", async () => {
        const spark = await mount({ values: [1] });

        expect(chart(spark).getAttribute("aria-hidden")).toBe("true");
        expect(chart(spark).hasAttribute("role")).toBe(false);
    });

    it("is a named image with a label", async () => {
        const spark = await mount({ values: [1], label: "Logins" });

        expect(chart(spark).getAttribute("role")).toBe("img");
        expect(chart(spark).getAttribute("aria-label")).toBe("Logins");
        expect(chart(spark).hasAttribute("aria-hidden")).toBe(false);
    });
});

describe("ak-spark-bar size", () => {
    it.each([
        [undefined, 32],
        ["sm", 24],
        ["md", 32],
        ["lg", 48],
    ] as const)("renders size=%s at %spx tall with a visible width", async (size, height) => {
        const spark = await mount({ values: [1, 2, 3], size });

        expect(spark.offsetHeight).toBe(height);
        expect(bars(spark)[0].getBoundingClientRect().width).toBeCloseTo(height / 6, 0);
    });

    it.each(["1.3", "1.5"])(
        "does not grow a line of text at line-height %s",
        async (lineHeight) => {
            const spark = await mountTemplate(
                html`<p style="font-size: 16px; line-height: ${lineHeight}">
                    Logins ${akSparkBar({ values: [1, 2, 3], size: "inline" })}
                </p>`,
            );

            const line = spark.closest("p")!;
            const height = line.getBoundingClientRect().height;

            expect(spark.offsetHeight).toBe(16);

            spark.remove();
            expect(height).toBeCloseTo(line.getBoundingClientRect().height, 1);
        },
    );

    it("fills its parent", async () => {
        const spark = await mountTemplate(
            html`<div style="width: 300px; height: 120px">
                ${akSparkBar({ values: [1, 2, 3], size: "fill" })}
            </div>`,
        );

        expect([spark.offsetWidth, spark.offsetHeight]).toEqual([300, 120]);
        expect(bars(spark)[2].getBoundingClientRect().height).toBe(120);

        // Three equal bars, less the two gaps of 2px.
        for (const bar of bars(spark)) {
            expect(bar.getBoundingClientRect().width).toBeCloseTo((300 - 4) / 3, 0);
        }
    });

    it("shrinks a long series to fit a narrow parent", async () => {
        const spark = await mountTemplate(
            html`<div style="width: 100px">${akSparkBar({ values: Array(30).fill(1) })}</div>`,
        );

        expect(spark.offsetWidth).toBe(100);

        expect(bars(spark).at(-1)!.getBoundingClientRect().right).toBeLessThanOrEqual(
            spark.getBoundingClientRect().right + 0.1,
        );
    });

    it("honors the hidden attribute", async () => {
        const spark = await mount({ values: [1], size: "fill" });
        spark.hidden = true;

        expect(getComputedStyle(spark).display).toBe("none");
    });
});

describe("ak-spark-bar color", () => {
    it.each(["light", "dark"])("gives every color its own fill in the %s theme", async (theme) => {
        document.documentElement.dataset.theme = theme;

        const fills = await Promise.all(
            sparkColors.map(async (color) => barColor(await mount({ values: [1], color }))),
        );

        expect(new Set(fills).size).toBe(sparkColors.length);
        expect(fills).not.toContain("rgba(0, 0, 0, 0)");
        expect(barColor(await mount({ values: [1] }))).toBe(fills[0]);
    });

    it("lets a consumer override the fill with the custom property", async () => {
        const spark = await mount({
            values: [1],
            color: "green",
            style: "--ak-c-spark-bar__bar--BackgroundColor: rgb(1, 2, 3)",
        });

        expect(barColor(spark)).toBe("rgb(1, 2, 3)");
    });
});

describe("ak-spark-bar embedded JSON values", () => {
    it("reads values from an embedded JSON script", async () => {
        const spark = await mountTemplate(
            html`<ak-spark-bar>
                <script type="application/json" data-prop="values">
                    [5, 10, 0]
                </script>
            </ak-spark-bar>`,
        );

        expect(heights(spark)).toEqual(["50%", "100%", "0%"]);
    });

    it("redraws when the embedded JSON script text changes", async () => {
        const spark = await mountTemplate(
            html`<ak-spark-bar>
                <script type="application/json" data-prop="values">
                    [1, 2]
                </script>
            </ak-spark-bar>`,
        );

        expect(heights(spark)).toEqual(["50%", "100%"]);

        const script = spark.querySelector('script[data-prop="values"]')!;
        script.textContent = "[4, 1, 2]";
        await new Promise((resolve) => setTimeout(resolve, 0));
        await spark.updateComplete;

        expect(heights(spark)).toEqual(["100%", "25%", "50%"]);
    });

    it("warns once for invalid embedded JSON and does not re-warn on later updates", async () => {
        const groupSpy = vi.spyOn(console, "groupCollapsed").mockImplementation(() => {});
        const tableSpy = vi.spyOn(console, "table").mockImplementation(() => {});
        const endSpy = vi.spyOn(console, "groupEnd").mockImplementation(() => {});

        try {
            const spark = await mountTemplate(
                html`<ak-spark-bar>
                    <script type="application/json" data-prop="values">
                        ["not", "numbers"]
                    </script>
                </ak-spark-bar>`,
            );

            expect(bars(spark)).toHaveLength(0);
            expect(tableSpy).toHaveBeenCalledTimes(1);

            spark.color = "red";
            await spark.updateComplete;

            expect(tableSpy).toHaveBeenCalledTimes(1);
        } finally {
            groupSpy.mockRestore();
            tableSpy.mockRestore();
            endSpy.mockRestore();
        }
    });
});
