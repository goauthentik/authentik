import "#elements/messages/MessageContainer";
import "../ak-radio-input.js";
import AkRadioInput from "../ak-radio-input.js";

import { inForm } from "#stories/form-host";

import { Meta } from "@storybook/web-components";

import { html, TemplateResult } from "lit";

const metadata: Meta<AkRadioInput<Record<string, number>>> = {
    title: "Components / Radio Input",
    component: "ak-radio-input",
    decorators: [inForm],
    parameters: {
        docs: {
            description: {
                component: "A stylized value control for radio buttons",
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

        <ul id="radio-message-pad" style="margin-top: 1em"></ul>
    </div>`;

const testOptions = [
    { label: "Option One", description: html`This is option one.`, value: { funky: 1 } },
    { label: "Option Two", description: html`This is option two.`, value: { invalid: 2 } },
    { label: "Option Three", description: html`This is option three.`, value: { weird: 3 } },
];

export const RadioInput = () => {
    const result = "";

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const displayChange = (ev: any) => {
        const root = ev.currentTarget.getRootNode() as ShadowRoot;

        root.getElementById("radio-message-pad")!.innerText =
            `Value selected: ${JSON.stringify(ev.target.value, null, 2)}`;
    };

    return container(
        html`<ak-radio-input
                @input=${displayChange}
                label="Test Radio Button"
                name="ak-test-radio-input"
                help="This is where you would read the help messages"
                .options=${testOptions}
            ></ak-radio-input>
            <div>${result}</div>`,
    );
};
