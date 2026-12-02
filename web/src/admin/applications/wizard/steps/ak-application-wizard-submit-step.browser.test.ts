import { ApplicationWizardSubmitStep } from "#admin/applications/wizard/steps/ak-application-wizard-submit-step";

import {
    type Application,
    type BlueprintImportResult,
    CoreApi,
    ManagedApi,
    PoliciesApi,
    type PolicyBinding,
    ProvidersApi,
    ProxyMode,
    type SAMLProvider,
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
    it.each([true, false])("preserves dryRun=%s in the application blueprint", async (dryRun) => {
        const submit = vi
            .spyOn(ManagedApi.prototype, "managedBlueprintsImportJsonCreate")
            .mockResolvedValue({ imported: true } as BlueprintImportResult);

        vi.spyOn(CoreApi.prototype, "coreApplicationsRetrieve").mockResolvedValue({
            provider: 1,
        } as Application);

        await step(dryRun, "oauth2provider").send();

        expect(submit).toHaveBeenCalledWith({
            requestBody: expect.objectContaining({
                entries: expect.arrayContaining([
                    expect.objectContaining({
                        model: "authentik_policies.policybinding",
                        identifiers: expect.objectContaining({
                            policy: "policy",
                            dry_run: dryRun,
                            target: { $type: "keyof", ref: "app" },
                        }),
                    }),
                ]),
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
