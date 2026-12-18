/**
 * @file Storybook stories for the default Alert component implementation
 */

import "../ak-alert";
import { akAlert, type AlertProps, levelNames } from "../ak-alert";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

type AlertStoryProps = AlertProps & { message: string };

const meta: Meta<AlertStoryProps> = {
    title: "Elements / <ak-alert>",
    component: "ak-alert",
    tags: ["autodocs"],
    parameters: {
        docs: {
            description: {
                component: `
Alerts are in-page elements intended to draw the user's attention and alert them to important
details. Alerts are used alongside form elements to warn users of potential mistakes they can
make, as well as in in-line documentation.

\`\`\`html
<ak-alert level="info" inline><p>This is the content of your alert!</p></ak-alert>
\`\`\`
`,
            },
        },
    },
    argTypes: {
        level: {
            options: levelNames,
            control: { type: "select" },
            description: "Severity of the alert",
            table: { defaultValue: { summary: "warning" } },
        },
        inline: { control: "boolean", description: "Flat, tinted presentation" },
        plain: { control: "boolean", description: "No border, background or padding" },
        icon: { control: "text", description: "Font Awesome icon class" },
        message: { control: "text", description: "Slotted content" },
    },
    args: {
        level: "warning",
        inline: false,
        plain: false,
        message: "You should be alarmed.",
    },
    render: ({ level, inline, plain, icon, message }) =>
        html`<div style="width: 32rem">
            <ak-alert
                level=${level ?? "warning"}
                ?inline=${inline}
                ?plain=${plain}
                icon=${icon ?? "fa-exclamation-circle"}
                ><p>${message}</p></ak-alert
            >
        </div>`,
};

export default meta;

type Story = StoryObj<AlertStoryProps>;

export const Default: Story = {};

export const Success: Story = {
    args: { level: "success", message: "He's a tribute to your genius!" },
};

export const Info: Story = {
    args: { level: "info", icon: "fa-coffee", message: "It is time for coffee." },
};

export const Danger: Story = {
    args: { level: "danger", message: "Danger, Will Robinson!  Danger!" },
};

export const Inline: Story = {
    args: { level: "info", inline: true, message: "Because some messages just sit there." },
};

export const Plain: Story = {
    args: { inline: true, plain: true, message: "Some alerts are just boring." },
};

export const LegacyLevelName: Story = {
    args: {
        level: "pf-m-success",
        message: "Don't worry, `pf-m-success`, they'll fix you to `success`. They always do",
    },
};

export const HelperFunction: Story = {
    render: () =>
        html`<div style="width: 32rem; display: grid; gap: 1rem">
            ${akAlert({ level: "info" }, "Created with the akAlert helper.")}
            ${akAlert({ level: "danger", icon: "fa-bomb" }, html`<p><em>HTML</em> go kaboom.</p>`)}
        </div>`,
};
