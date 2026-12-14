import { ApplicationWizardSubmitStep } from "#admin/applications/wizard/steps/ak-application-wizard-submit-step";

import {
    CoreApi,
    type PolicyBinding,
    ProxyMode,
    type TransactionApplicationResponse,
} from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => vi.restoreAllMocks());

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
});
