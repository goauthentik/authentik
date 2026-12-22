import "#admin/applications/wizard/steps/ak-application-wizard-application-step";
import { WizardUpdateEvent } from "#components/ak-wizard/events";
import { wizardStepContext } from "#components/ak-wizard/WizardContexts";

import type { ApplicationWizardContext } from "#admin/applications/wizard/steps/providers/shared";

import { afterEach, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

import { ContextProvider } from "@lit/context";

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();
    vi.unstubAllEnvs();
});

it.each(["/app/%(username)s", "https://%(username)s.example.com/"])(
    "accepts the launch URL %s, which the server accepts",
    async (metaLaunchUrl) => {
        // The icon field links to the docs, and the test build defines no docs URL.
        vi.stubEnv("AK_DOCS_URL", "https://docs.goauthentik.io");

        const container = document.createElement("div");

        new ContextProvider(container, {
            context: wizardStepContext,
            initialValue: { currentStep: "application", stepLabels: [] },
        });

        containers.push(container);
        document.body.append(container);

        const step = document.createElement("ak-application-wizard-application-step");
        step.slot = "application";

        step.wizard = {
            app: { name: "Example", slug: "example", metaLaunchUrl },
            errors: {},
        } as ApplicationWizardContext;

        container.append(step);

        const updates: WizardUpdateEvent<unknown>[] = [];
        container.addEventListener(WizardUpdateEvent.eventName, (event) => updates.push(event));

        await page.getByRole("button", { name: "Next" }).click();

        expect(updates).toHaveLength(1);
    },
);
