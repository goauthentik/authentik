import "./FormPage.js";
import { Form } from "#elements/forms/Form";
import { clearNavigationGuards, mayNavigate } from "#elements/router/core/guards";

import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { page } from "vitest/browser";

import { html } from "lit";

class TestForm extends Form<{ name: string }> {
    protected override send(): Promise<unknown> {
        return Promise.resolve({ ok: true });
    }

    protected override renderForm() {
        return html`<input name="name" aria-label="Name" />`;
    }
}

customElements.define("ak-test-form-page-form", TestForm);

const containers: HTMLElement[] = [];

function mount(template: unknown): HTMLElement {
    const container = document.createElement("div");

    containers.push(container);
    document.body.append(container);

    // @ts-expect-error `renderLit` is added to `page` by test/lit/setup.js.
    page.renderLit(template, container);

    return container;
}

const destination = () => new URL("/if/admin/flow/stages/invitations", window.location.origin);

describe("ak-form-page", () => {
    beforeEach(() => history.replaceState(null, "", "/if/admin/flow/stages/invitations/new"));

    afterEach(() => {
        while (containers.length) containers.pop()!.remove();

        clearNavigationGuards();
        history.replaceState(null, "", "/");
    });

    test("takes over the slotted form's chrome", async () => {
        const container = mount(
            html`<ak-form-page page-title="New thing">
                <ak-test-form-page-form></ak-test-form-page-form>
            </ak-form-page>`,
        );

        const form = container.querySelector<TestForm>("ak-test-form-page-form")!;

        await form.updateComplete;
        await container.querySelector("ak-form-page")!.updateComplete;

        expect(form.chrome).toBe("host");
    });

    test("renders the form's submit button and a cancel link", async () => {
        mount(
            html`<ak-form-page
                page-title="New thing"
                cancel-href="/if/admin/flow/stages/invitations"
            >
                <ak-test-form-page-form></ak-test-form-page-form>
            </ak-form-page>`,
        );

        await expect.element(page.getByRole("button", { name: /create/i })).toBeInTheDocument();
        await expect.element(page.getByRole("link", { name: /cancel/i })).toBeInTheDocument();
    });

    test("guards a navigation away once the form has been edited", async () => {
        mount(
            html`<ak-form-page page-title="New thing">
                <ak-test-form-page-form></ak-test-form-page-form>
            </ak-form-page>`,
        );

        await expect.element(page.getByLabelText("Name")).toBeInTheDocument();

        expect(mayNavigate(destination()), "an untouched form lets go").toBe(true);

        await page.getByLabelText("Name").fill("typed");

        expect(mayNavigate(destination()), "an edited form asks first").toBe(false);
    });

    test("stops guarding once disconnected", async () => {
        const container = mount(
            html`<ak-form-page page-title="New thing">
                <ak-test-form-page-form></ak-test-form-page-form>
            </ak-form-page>`,
        );

        await expect.element(page.getByLabelText("Name")).toBeInTheDocument();

        const input = container
            .querySelector<TestForm>("ak-test-form-page-form")!
            .renderRoot.querySelector("input")!;

        input.dispatchEvent(new Event("input", { bubbles: true, composed: true }));

        expect(mayNavigate(destination())).toBe(false);

        container.remove();

        expect(mayNavigate(destination()), "a page left behind must not block the app").toBe(true);
    });
});
