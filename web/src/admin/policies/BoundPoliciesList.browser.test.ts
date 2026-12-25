import { ApplicationEntitlementsPage } from "#admin/applications/entitlements/ApplicationEntitlementPage";
import { BoundPoliciesList } from "#admin/policies/BoundPoliciesList";
import { PolicyBindingForm } from "#admin/policies/PolicyBindingForm";

import { type ApplicationEntitlement, PoliciesApi, type PolicyBinding } from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

import { render } from "lit";

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

describe("BoundPoliciesList", () => {
    it.each([{ user: 1 }, { group: "group" }, { policy: "policy" }])(
        "links dry-run results using the serialized binding key for %j",
        (subject) => {
            const list = new BoundPoliciesList();
            const container = document.createElement("div");

            const binding = {
                pk: "12345678-1234-5678-1234-567812345678",
                dryRun: true,
                order: 0,
                ...subject,
            } as PolicyBinding;

            render(list["row"](binding).at(-1), container);
            const link = container.querySelector("a");
            expect(link).not.toBeNull();
            const href = decodeURIComponent(link!.href);
            expect(href).toContain("context.binding.pk");
            expect(href).toContain("12345678123456781234567812345678");
            expect(href).not.toContain("policy_binding_uuid");
        },
    );

    it("omits the dry-run results link when hidden for the target", () => {
        const list = new BoundPoliciesList();
        list.hideDryRun = true;
        const container = document.createElement("div");

        const binding = { pk: "binding", dryRun: true, order: 0, user: 1 } as PolicyBinding;

        render(list["row"](binding).at(-1), container);
        expect(container.querySelector("button")).not.toBeNull();
        expect(container.querySelector("a")).toBeNull();
    });

    it("hides dry-run when binding to an application entitlement", async () => {
        vi.spyOn(PoliciesApi.prototype, "policiesBindingsList").mockResolvedValue({
            results: [],
            autocomplete: {},
            pagination: {
                next: 0,
                previous: 0,
                count: 0,
                current: 1,
                totalPages: 1,
                startIndex: 0,
                endIndex: 0,
            },
        });

        const page = new ApplicationEntitlementsPage();

        render(
            page.renderExpanded({ pbmUuid: "entitlement" } as ApplicationEntitlement),
            document.body,
        );

        const list = document.body.querySelector("ak-bound-policies-list");
        expect(list).not.toBeNull();

        await expect
            .poll(() => list!.renderRoot.querySelector("button.pf-m-primary"))
            .not.toBeNull();

        list!.renderRoot.querySelector<HTMLButtonElement>("button.pf-m-primary")!.click();

        await expect.poll(() => document.querySelector("ak-policy-binding-form")).not.toBeNull();

        const form = document.querySelector<PolicyBindingForm>("ak-policy-binding-form")!;

        await expect.poll(() => form.renderRoot.querySelector('[name="negate"]')).not.toBeNull();
        expect(form.renderRoot.querySelector('[name="dryRun"]')).toBeNull();
    });
});
