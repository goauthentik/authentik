import "#elements/forms/HorizontalFormElement";
import { AKControlElement } from "#elements/ControlElement";

import { ApplicationWizardProviderForm } from "#admin/applications/wizard/steps/providers/ApplicationWizardProviderForm";

import type { OAuth2Provider } from "@goauthentik/api";

import { afterEach, expect, it } from "vitest";

import { html } from "lit";

class TestListControl extends AKControlElement<string[]> {
    public name: string | null = null;

    public toJSON() {
        return ["first", "second"];
    }
}

class TestProviderForm extends ApplicationWizardProviderForm<OAuth2Provider> {
    public label = "Test provider";

    protected render() {
        return html`<form id="providerform">
            <ak-form-element-horizontal name="items">
                <ak-test-list-control></ak-test-list-control>
            </ak-form-element-horizontal>
        </form>`;
    }
}

customElements.define("ak-test-list-control", TestListControl);
customElements.define("ak-test-provider-form", TestProviderForm);

afterEach(() => {
    document.body.replaceChildren();
});

it("serializes a list control inside a form row once", async () => {
    const form = document.createElement("ak-test-provider-form") as TestProviderForm;
    document.body.append(form);
    await form.updateComplete;

    expect(form.formValues).toEqual({ items: ["first", "second"] });
});
