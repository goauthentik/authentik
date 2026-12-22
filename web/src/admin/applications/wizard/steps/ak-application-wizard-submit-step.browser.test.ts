import { AKRefreshEvent } from "#common/events";

import { renderModal } from "#elements/dialogs";

import { WizardNavigationEvent } from "#components/ak-wizard/events";

import { AKApplicationWizard } from "#admin/applications/wizard/ak-application-wizard";
import { ApplicationWizardSubmitStep } from "#admin/applications/wizard/steps/ak-application-wizard-submit-step";

import {
    type Application,
    CoreApi,
    PoliciesApi,
    type PolicyBinding,
    ProvidersApi,
    ProxyMode,
    type SAMLProvider,
    type TransactionApplicationResponse,
} from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";
import { page, userEvent } from "vitest/browser";

afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    document.body.replaceChildren();
});

function step(dryRun: boolean, providerModel: string) {
    const element = new ApplicationWizardSubmitStep();

    element.wizard = {
        app: { name: "Dry-run test", slug: "dry-run-test" },
        providerModel,
        provider: {},
        proxyMode: ProxyMode.Proxy,
        bindings: [{ policy: "policy", order: 0, dryRun } as PolicyBinding],
        currentBinding: -1,
        errors: {},
    };

    return element;
}

describe("ApplicationWizardSubmitStep", () => {
    it.each(["Finish", "Close", "Header X", "Escape", "Cancel"])(
        "refreshes the opener only after saving when exiting with %s",
        async (exit) => {
            vi.stubEnv("AK_DOCS_URL", "https://docs.goauthentik.io");

            vi.spyOn(CoreApi.prototype, "coreTransactionalApplicationsUpdate").mockResolvedValue(
                {} as TransactionApplicationResponse,
            );

            vi.spyOn(CoreApi.prototype, "coreApplicationsRetrieve").mockResolvedValue(
                {} as Application,
            );

            const root = document.createElement("ak-message-container");
            root.id = "interface-root";
            document.body.append(root);
            const wizard = new AKApplicationWizard();
            wizard.refresh = vi.fn().mockResolvedValue(undefined);
            const refresh = vi.fn().mockResolvedValue(undefined);
            wizard.finalHandler = refresh;
            root.addEventListener(AKRefreshEvent.eventName, refresh);

            const closed = renderModal(wizard, {
                invokerElement: root,
                parentElement: document.body,
            });

            await wizard.updateComplete;
            const submit = wizard.querySelector("ak-application-wizard-submit-step")!;
            submit.wizard = step(false, "oauth2provider").wizard;
            submit.dispatchEvent(new WizardNavigationEvent({ enable: "submit" }, "submit"));

            if (exit !== "Cancel") {
                await submit.send();
                await submit.updateComplete;
            }

            if (exit === "Header X") {
                await page.getByRole("banner").getByRole("button", { name: "Close" }).click();
            } else if (exit === "Escape") {
                await userEvent.keyboard("{Escape}");
            } else {
                await page
                    .getByRole("navigation", { name: "Wizard navigation" })
                    .getByRole("button", { name: exit })
                    .click();
            }

            await closed;

            expect(refresh).toHaveBeenCalledTimes(exit === "Cancel" ? 0 : 1);
        },
    );

    it.each([true, false])("preserves dryRun=%s in the application transaction", async (dryRun) => {
        const submit = vi
            .spyOn(CoreApi.prototype, "coreTransactionalApplicationsUpdate")
            .mockResolvedValue({} as TransactionApplicationResponse);

        await step(dryRun, "oauth2provider").send();

        expect(submit).toHaveBeenCalledWith({
            transactionApplicationRequest: expect.objectContaining({
                policyBindings: [expect.objectContaining({ policy: "policy", dryRun })],
            }),
        });
    });

    it.each([true, false])("preserves dryRun=%s when importing SAML metadata", async (dryRun) => {
        vi.spyOn(ProvidersApi.prototype, "providersSamlImportMetadataCreate").mockResolvedValue({
            pk: 1,
        } as SAMLProvider);

        vi.spyOn(CoreApi.prototype, "coreApplicationsCreate").mockResolvedValue({
            pk: "application",
        } as Application);

        const createBinding = vi
            .spyOn(PoliciesApi.prototype, "policiesBindingsCreate")
            .mockResolvedValue({} as PolicyBinding);

        await step(dryRun, "samlproviderimportmodel").send();

        expect(createBinding).toHaveBeenCalledWith({
            policyBindingRequest: expect.objectContaining({
                target: "application",
                policy: "policy",
                dryRun,
            }),
        });
    });
});
