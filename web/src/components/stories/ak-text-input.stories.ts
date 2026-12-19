import "#elements/messages/MessageContainer";
import "../ak-text-input.js";
import AkTextInput from "../ak-text-input.js";

import { inForm } from "#stories/form-host";

import { Meta } from "@storybook/web-components";

import { html, TemplateResult } from "lit";

const metadata: Meta<AkTextInput> = {
    title: "Components / Text Input",
    component: "ak-text-input",
    decorators: [inForm],
    parameters: {
        docs: {
            description: {
                component: "A stylized value control for text input",
            },
        },
    },
};

export default metadata;

const container = (testItem: TemplateResult) =>
    html` <div style="padding: 2em">
        <style>
            li {
                display: block;
            }
            p {
                margin-top: 1em;
            }
        </style>

        ${testItem}

        <ul id="text-message-pad" style="color: #fff; margin-top: 1em"></ul>
    </div>`;

export const TextInput = () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const displayChange = (ev: any) => {
        const root = ev.currentTarget.getRootNode() as ShadowRoot;

        root.getElementById("text-message-pad")!.innerText =
            `Value selected: ${JSON.stringify(ev.target.value, null, 2)}`;
    };

    return container(
        html`<ak-text-input
            @input=${displayChange}
            label="Test Text Input"
            name="ak-test-text-input"
            help="This is where you would read the help messages"
        ></ak-text-input>`,
    );
};
