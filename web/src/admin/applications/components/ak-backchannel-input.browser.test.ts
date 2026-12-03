import "#admin/applications/components/ak-backchannel-input";
import { createPaginatedResponse } from "#common/api/responses";

import { type Provider, ProvidersApi } from "@goauthentik/api";

import { afterEach, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

const containers: HTMLElement[] = [];

afterEach(() => {
    for (const container of containers.splice(0)) container.remove();
    vi.restoreAllMocks();
});

function provider(pk: number, name: string): Provider {
    return {
        pk,
        name,
        component: "ak-provider-scim-form",
        assignedApplicationSlug: null,
        assignedApplicationName: null,
        assignedBackchannelApplicationSlug: null,
        assignedBackchannelApplicationName: null,
        verboseName: "SCIM Provider",
        verboseNamePlural: "SCIM Providers",
        metaModelName: "authentik_providers_scim.scimprovider",
    };
}

it("keeps the existing providers when another one is picked", async () => {
    const existing = provider(1, "SCIM existing");
    const added = provider(2, "SCIM added");

    vi.spyOn(ProvidersApi.prototype, "providersAllList").mockResolvedValue(
        createPaginatedResponse([existing, added]),
    );

    const confirm = vi.fn(() => Promise.resolve());
    const input = document.createElement("ak-backchannel-providers-input");
    // Closing the modal looks up the interface root.
    input.id = "interface-root";
    input.label = "Backchannel Providers";
    input.providers = [existing];
    input.confirm = confirm;
    input.remover = () => () => {};
    containers.push(input);
    document.body.append(input);
    await input.updateComplete;

    input.querySelector("button")!.click();
    await page.getByRole("checkbox", { name: 'Select "SCIM added" row' }).click();
    await page.getByRole("button", { name: "Confirm" }).click();

    await expect.poll(() => confirm.mock.calls).toEqual([[[existing, added]]]);
});
