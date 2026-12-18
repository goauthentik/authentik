import { FormLabelProps, renderLabel } from "#elements/renderLabel";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

type LabelStoryArgs = FormLabelProps & { text: string };

const metadata: Meta<LabelStoryArgs> = {
    title: "Elements / Label Renderer",
    parameters: {
        docs: {
            description: {
                component: `
# Label

Renders a stock Patternfly form label. Components using this will need to include the correct CSS.
\`required\` shows a required marker and sets ARIA correctly.
`,
            },
        },
    },
    argTypes: {
        text: { control: "text" },
        htmlFor: { control: "text" },
        required: { control: "boolean" },
        className: { control: "text" },
    },
    args: { text: "Username", htmlFor: "story-input", required: false },
    render: ({ text, ...props }) =>
        html`<div class="pf-c-form__group">
            <div class="pf-c-form__group-label">${renderLabel(props, text)}</div>
            <div class="pf-c-form__group-control">
                <input class="pf-c-form-control" id=${props.htmlFor ?? ""} type="text" />
            </div>
        </div>`,
};

export default metadata;

type Story = StoryObj<LabelStoryArgs>;

export const Optional: Story = {};

export const Required: Story = {
    args: { required: true },
};

export const Empty: Story = {
    args: { text: "" },
};
