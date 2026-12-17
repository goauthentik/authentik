import type { AkTextInput } from "#components/ak-text-input";

import { KERBEROS_ENCTYPES, renderForm } from "#admin/providers/kerberos/KerberosProviderFormForm";

import type { KerberosProvider } from "@goauthentik/api";

import { afterEach, describe, expect, it } from "vitest";

import { render } from "lit";

const mounted = new Set<HTMLElement>();

async function mount(provider: Partial<KerberosProvider>): Promise<HTMLFormElement> {
    const form = document.body.appendChild(document.createElement("form"));

    mounted.add(form);
    render(renderForm({ provider }), form);

    await Promise.all(
        Array.from(form.querySelectorAll<AkTextInput>("ak-text-input"), (el) => el.updateComplete),
    );

    return form;
}

function realmInput(form: HTMLFormElement): HTMLInputElement {
    const realm = form.querySelector<AkTextInput>('ak-text-input[name="realm"]')!;

    return realm.renderRoot.querySelector<HTMLInputElement>("input")!;
}

/** Every field name in the form. A text input and its inner controls share a name. */
function fieldNames(form: HTMLFormElement): string[] {
    const names = form.querySelectorAll<HTMLElement>("[name]");

    return Array.from(new Set(Array.from(names, (el) => el.getAttribute("name")!))).sort();
}

afterEach(() => {
    for (const form of mounted) form.remove();
    mounted.clear();
});

describe("Kerberos provider form", () => {
    it("lets a new provider choose its realm", async () => {
        const form = await mount({});

        expect(realmInput(form).readOnly).toBe(false);
        expect(realmInput(form).required).toBe(true);
    });

    it("doesn't let an existing provider change its realm", async () => {
        const form = await mount({ pk: 1, realm: "EXAMPLE.COM" });

        expect(realmInput(form).readOnly).toBe(true);
        expect(realmInput(form).value).toBe("EXAMPLE.COM");
    });

    it("submits only the realm, name, lifetimes and decision age, never encryption types", async () => {
        const form = await mount({});

        expect(fieldNames(form)).toEqual([
            "maxRenewableLifetime",
            "maxTicketLifetime",
            "name",
            "policyMaxAge",
            "realm",
        ]);
    });

    it("defaults the lifetimes and decision age to the server defaults", async () => {
        const form = await mount({});

        const value = (name: string) =>
            form.querySelector<AkTextInput>(`ak-text-input[name="${name}"]`)!.value;

        expect(value("maxTicketLifetime")).toBe("hours=10");
        expect(value("maxRenewableLifetime")).toBe("days=7");
        expect(value("policyMaxAge")).toBe("minutes=30");
    });

    it("keeps an existing provider's decision age", async () => {
        const form = await mount({ pk: 1, realm: "EXAMPLE.COM", policyMaxAge: "hours=1" });

        const input = form.querySelector<AkTextInput>('ak-text-input[name="policyMaxAge"]')!;

        expect(input.value).toBe("hours=1");
    });

    it("shows the fixed AES-SHA2 encryption types read-only", async () => {
        const form = await mount({});

        const list = form.querySelector('[data-test-id="kerberos-enctypes"]')!;
        const enctypes = Array.from(list.querySelectorAll("li"), (li) => li.textContent?.trim());

        expect(enctypes).toEqual(KERBEROS_ENCTYPES);
        // Nothing next to the list can be edited
        expect(list.parentElement!.querySelectorAll("input, select, textarea")).toHaveLength(0);
    });
});
