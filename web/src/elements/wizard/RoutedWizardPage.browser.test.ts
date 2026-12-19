import "./RoutedWizardPage.js";
import { defineWizard } from "#elements/wizard/define";
import type { RoutedWizardPage } from "#elements/wizard/RoutedWizardPage";

import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { page } from "vitest/browser";

import { html } from "lit";

interface State {
    type: string | null;
    name: string;
}

const MOUNT = "/if/admin/core/things/new";

const wizard = defineWizard<State>({
    id: "test",
    initialState: () => ({ type: null, name: "" }),
    phases: [
        {
            id: "type",
            label: "Choose type",
            steps: () => [
                {
                    id: "type",
                    label: () => "Choose type",
                    url: {
                        kind: "path",
                        read: (state) => state.type ?? undefined,
                        write: (state, value) => ({ ...state, type: value }),
                    },
                    complete: (state) => !!state.type,
                    render: ({ update }) =>
                        html`<button type="button" @click=${() => update({ type: "alpha" })}>
                            Pick alpha
                        </button>`,
                },
            ],
        },
        {
            id: "configure",
            label: "Configuration",
            steps: (state) =>
                state.type
                    ? [
                          {
                              id: "configure",
                              label: () => "Configuration",
                              render: () => html`<p>Configuring ${state.type}</p>`,
                          },
                      ]
                    : [],
        },
    ],
});

const containers: HTMLElement[] = [];

function mount(url: string): RoutedWizardPage<State> {
    history.replaceState(null, "", url);

    const container = document.createElement("div");

    containers.push(container);
    document.body.append(container);

    // @ts-expect-error `renderLit` is added to `page` by test/lit/setup.js.
    page.renderLit(
        html`<ak-routed-wizard
            .wizard=${wizard}
            .mountPath=${MOUNT}
            page-title="New thing"
            submit-label="Create"
        ></ak-routed-wizard>`,
        container,
    );

    return container.querySelector("ak-routed-wizard") as RoutedWizardPage<State>;
}

describe("ak-routed-wizard", () => {
    beforeEach(() => history.replaceState(null, "", MOUNT));

    afterEach(() => {
        while (containers.length) containers.pop()!.remove();

        history.replaceState(null, "", "/");
    });

    test("shows every phase before anything is chosen", async () => {
        mount(MOUNT);

        await expect.element(page.getByText("Choose type")).toBeInTheDocument();
        await expect.element(page.getByText("Configuration")).toBeInTheDocument();
    });

    test("names the first step in the URL", async () => {
        const host = mount(MOUNT);

        await host.updateComplete;

        expect(window.location.pathname).toBe(`${MOUNT}/type`);
    });

    test("offers Next while a phase is still pending, not Finish", async () => {
        mount(MOUNT);

        await expect.element(page.getByRole("button", { name: "Next" })).toBeInTheDocument();
    });

    test("puts an answer in the URL and opens the phase it decides", async () => {
        const host = mount(MOUNT);

        await expect.element(page.getByText("Pick alpha")).toBeInTheDocument();
        await page.getByText("Pick alpha").click();
        await host.updateComplete;

        expect(window.location.pathname).toBe(`${MOUNT}/alpha/type`);

        await page.getByRole("button", { name: "Next" }).click();
        await host.updateComplete;

        expect(window.location.pathname).toBe(`${MOUNT}/alpha/configure`);
        await expect.element(page.getByText("Configuring alpha")).toBeInTheDocument();
    });

    test("a deep link skips the step the URL already answers", async () => {
        mount(`${MOUNT}/alpha`);

        await expect.element(page.getByText("Configuring alpha")).toBeInTheDocument();
        expect(window.location.pathname).toBe(`${MOUNT}/alpha/configure`);
    });

    test("walks a URL back to the first unanswered step", async () => {
        const host = mount(`${MOUNT}/configure`);

        await host.updateComplete;

        expect(window.location.pathname).toBe(`${MOUNT}/type`);
    });

    test("offers Finish on the last step", async () => {
        mount(`${MOUNT}/alpha`);

        await expect.element(page.getByRole("button", { name: "Create" })).toBeInTheDocument();
    });

    test("goes back a step", async () => {
        const host = mount(`${MOUNT}/alpha`);

        await expect.element(page.getByRole("button", { name: "Back" })).toBeInTheDocument();
        await page.getByRole("button", { name: "Back" }).click();
        await host.updateComplete;

        expect(window.location.pathname).toBe(`${MOUNT}/alpha/type`);
    });
});
