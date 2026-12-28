/**
 * @file Storybook stories for the SparkBar component
 */

import "#elements/ak-spark-bar";
import { akSparkBar, sparkColors, type SparkBarProps, sparkSizes } from "#elements/ak-spark-bar";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

const LOGINS = [12, 19, 8, 25, 31, 4, 17];

const meta: Meta<SparkBarProps> = {
    title: "Elements / <ak-spark-bar>",
    component: "ak-spark-bar",
    tags: ["autodocs"],
    parameters: {
        docs: {
            description: {
                component: "A bar-chart sparkline.",
            },
        },
    },
    argTypes: {
        values: { control: "object" },
        size: { control: { type: "select" }, options: sparkSizes },
        color: { control: { type: "select" }, options: sparkColors },
        label: { control: "text" },
    },
    args: {
        values: LOGINS,
        size: "md",
        color: "blue",
        label: "Logins, last 7 days",
    },
    render: (args) => akSparkBar(args),
};

export default meta;

type Story = StoryObj<SparkBarProps>;

const describe = (story: string) => ({ docs: { description: { story } } });

export const Default: Story = {};

export const Sizes: Story = {
    parameters: describe("Basic sizes. Width follows from the number of values."),
    render: ({ size: _size, ...args }) =>
        html`<div style="display: flex; align-items: flex-end; gap: 2rem">
            ${(["sm", "md", "lg"] as const).map((size) => akSparkBar({ ...args, size }))}
        </div>`,
};

export const DynamicValues: Story = {
    parameters: describe("Basic sizes, but gets its data from embedded values"),
    render: () =>
        html`<div style="display: flex; align-items: flex-end; gap: 2rem">
            <ak-spark-bar color="blue" size="lg" label="Logins, last 7 days" theme="light">
                <script type="application/json" data-prop="values">
                    [12, 19, 8, 25, 31, 4, 17]
                </script>
            </ak-spark-bar>
        </div>`,
};

export const Inline: Story = {
    parameters: describe("Fits into the text and does not change the line spacing."),
    render: ({ size: _size, ...args }) => {
        const spark = akSparkBar({ ...args, size: "inline" });

        return html`<div style="max-width: 30rem">
            <h2 style="font-size: var(--ak-global--font-size--2xl)">Logins ${spark}</h2>
            <p>
                There were 116 logins ${spark} over the last seven days. The busiest day had 31, and
                the quietest had 4 ${spark}, which is typical for a weekend.
            </p>
        </div>`;
    },
};

export const Fill: Story = {
    parameters: describe(
        "Fills the width and height of its parent. Parent <em>must</em> have a height.",
    ),
    render: ({ size: _size, ...args }) =>
        html`<div
            style="width: 20rem; height: 8rem; border: 1px solid var(--ak-global--color--border)"
        >
            ${akSparkBar({ ...args, size: "fill" })}
        </div>`,
};

export const Colors: Story = {
    render: ({ color: _color, ...args }) =>
        html`<div style="display: flex; gap: 2rem">
            ${sparkColors.map((color) => akSparkBar({ ...args, color }))}
        </div>`,
};

export const NoActivity: Story = {
    parameters: describe("An all-zero series is a flat baseline rather than an empty space."),
    args: { values: [0, 0, 0, 0, 0, 0, 0] },
};
