import type { AkTextInput } from "#components/ak-text-input";

import { KerberosServiceForm } from "#admin/providers/kerberos/KerberosServiceForm";

import { type KerberosService, PolicyEngineMode, ProvidersApi } from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

const existing: KerberosService = {
    pk: "8f2b8c1e-0000-4000-8000-000000000001",
    pbmUuid: "8f2b8c1e-0000-4000-8000-000000000001",
    provider: 7,
    name: "NFS",
    principal: "nfs/nfs.example.com",
    fullPrincipal: "nfs/nfs.example.com@EXAMPLE.COM",
    policyEngineMode: PolicyEngineMode.All,
    bindingCount: 2,
};

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

async function mount(
    props: Partial<Pick<KerberosServiceForm, "instance" | "providerPk" | "realm">> = {},
) {
    const form = new KerberosServiceForm();
    Object.assign(form, props);
    document.body.append(form);
    await form.updateComplete;

    await expect
        .poll(() => form.renderRoot.querySelector('ak-text-input[name="principal"]'))
        .not.toBeNull();

    const inputs = form.renderRoot.querySelectorAll<AkTextInput>("ak-text-input");
    await Promise.all(Array.from(inputs, (input) => input.updateComplete));

    return form;
}

function input(form: KerberosServiceForm, name: string): HTMLInputElement {
    const field = form.renderRoot.querySelector<AkTextInput>(`ak-text-input[name="${name}"]`)!;

    return field.renderRoot.querySelector<HTMLInputElement>("input")!;
}

describe("Kerberos service form", () => {
    it("asks for a required principal without the realm", async () => {
        const form = await mount({ providerPk: 7, realm: "EXAMPLE.COM" });

        const principal = input(form, "principal");

        expect(principal.required).toBe(true);
        expect(principal.placeholder).toBe("nfs/nfs.example.com");
        expect(form.renderRoot.textContent).toContain("nfs/nfs.example.com@EXAMPLE.COM");
    });

    it("has no provider field", async () => {
        const form = await mount({ providerPk: 7 });

        expect(form.renderRoot.querySelector('[name="provider"]')).toBeNull();
        expect(form.toJSON()).not.toHaveProperty("provider");
    });

    it("registers a new service on the provider it was opened from", async () => {
        const create = vi
            .spyOn(ProvidersApi.prototype, "providersKerberosServicesCreate")
            .mockResolvedValue(existing);

        const form = await mount({ providerPk: 7 });

        await form.send({
            name: "NFS",
            principal: "nfs/nfs.example.com",
            policyEngineMode: PolicyEngineMode.Any,
        });

        expect(create).toHaveBeenCalledExactlyOnceWith({
            kerberosServiceRequest: {
                provider: 7,
                name: "NFS",
                principal: "nfs/nfs.example.com",
                policyEngineMode: PolicyEngineMode.Any,
            },
        });
    });

    it("sends what was typed into the form", async () => {
        const create = vi
            .spyOn(ProvidersApi.prototype, "providersKerberosServicesCreate")
            .mockResolvedValue(existing);

        const form = await mount({ providerPk: 7 });

        for (const [name, value] of [
            ["name", "NFS"],
            ["principal", "nfs/nfs.example.com"],
        ]) {
            const field = input(form, name);
            field.value = value;
            field.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
        }

        await form.send(form.toJSON());

        expect(create.mock.calls[0]?.[0].kerberosServiceRequest).toMatchObject({
            provider: 7,
            name: "NFS",
            principal: "nfs/nfs.example.com",
        });
    });

    it("doesn't create a service without a provider", async () => {
        const create = vi.spyOn(ProvidersApi.prototype, "providersKerberosServicesCreate");

        const form = await mount();

        await expect(form.send({ name: "NFS", principal: "nfs/nfs.example.com" })).rejects.toThrow(
            /provider/,
        );

        expect(create).not.toHaveBeenCalled();
    });

    it("updates an existing service without moving it to another provider", async () => {
        const update = vi
            .spyOn(ProvidersApi.prototype, "providersKerberosServicesPartialUpdate")
            .mockResolvedValue(existing);

        const form = await mount({ instance: existing, providerPk: 99 });

        expect(input(form, "principal").value).toBe("nfs/nfs.example.com");

        await form.send({
            name: "NFS server",
            principal: "nfs/nfs.example.com",
            policyEngineMode: PolicyEngineMode.All,
        });

        expect(update).toHaveBeenCalledExactlyOnceWith({
            pbmUuid: existing.pk,
            patchedKerberosServiceRequest: {
                name: "NFS server",
                principal: "nfs/nfs.example.com",
                policyEngineMode: PolicyEngineMode.All,
            },
        });
    });
});
