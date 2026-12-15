import { AKElement } from "#elements/Base";
import { Form } from "#elements/forms/Form";

import type { Decorator } from "@storybook/web-components";

import { html } from "lit";
import { customElement, property } from "lit/decorators.js";

const preventSubmit = (event: SubmitEvent) => event.preventDefault();

/**
 * Import and provide the styling context of ak-form, so that our lightDOM components (in
 * `./src/components`) are styled correctly when rendered by Storybook.
 */
@customElement("ak-storybook-form-host")
export class StoryFormHost extends AKElement {
    static styles = Form.styles;

    @property({ attribute: false })
    public content: unknown = null;

    protected render() {
        return html`<form class="pf-c-form pf-m-horizontal" @submit=${preventSubmit}>
            ${this.content}
        </form>`;
    }
}

export const inForm: Decorator = (story) =>
    html`<ak-storybook-form-host .content=${story()}></ak-storybook-form-host>`;

declare global {
    interface HTMLElementTagNameMap {
        "ak-storybook-form-host": StoryFormHost;
    }
}
