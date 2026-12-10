import { PropertyMappingTestForm } from "#admin/property-mappings/PropertyMappingTestForm";

import {
    CoreApi,
    GroupFromJSON,
    PropertyMappingFromJSON,
    PropertymappingsApi,
    type PropertyMappingTestExample,
    UserFromJSON,
} from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { page } from "vitest/browser";

const SCIM_EXAMPLES: PropertyMappingTestExample[] = [
    {
        name: "SCIM User",
        context: { data: { userName: "jdoe", name: { givenName: "Jane" } } },
    },
    {
        name: "SCIM Group",
        context: { data: { displayName: "Engineering" } },
    },
];

beforeEach(() => {
    const empty = {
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
    };

    vi.spyOn(CoreApi.prototype, "coreUsersList").mockResolvedValue(empty);
    vi.spyOn(CoreApi.prototype, "coreGroupsList").mockResolvedValue(empty);
});

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

describe("PropertyMappingTestForm", () => {
    it("fills only the context from a server example and never sends user 0", async () => {
        const examples = vi
            .spyOn(PropertymappingsApi.prototype, "propertymappingsAllTestExamplesList")
            .mockResolvedValue(SCIM_EXAMPLES);

        const create = vi
            .spyOn(PropertymappingsApi.prototype, "propertymappingsAllTestCreate")
            .mockResolvedValue({ result: "{}", successful: true });

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        // Submitting shows a toast, which needs a root interface and a message container.
        form.id = "interface-root";
        document.body.append(document.createElement("ak-message-container"), form);

        await page.getByRole("button", { name: "SCIM Group", exact: true }).click();

        expect(examples).toHaveBeenCalledWith({ pmUuid: "scim-mapping" });

        await expect
            .element(page.getByRole("group", { name: "Example Context Data" }))
            .toBeVisible();

        await form.updateComplete;
        const data = form.toJSON();

        expect(data.context).toEqual(SCIM_EXAMPLES[1].context);
        expect(data.user).toBeNull();

        await form.submit(new SubmitEvent("submit"));

        expect(create).toHaveBeenCalledWith({
            pmUuid: "scim-mapping",
            propertyMappingTestRequest: {
                user: null,
                group: null,
                context: SCIM_EXAMPLES[1].context,
            },
            formatResult: true,
        });
    });

    it("keeps the chosen user and group and resets edits when an example is chosen again", async () => {
        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsAllTestExamplesList",
        ).mockResolvedValue(SCIM_EXAMPLES);

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        document.body.append(form);

        const userButton = page.getByRole("button", { name: "SCIM User", exact: true });
        await expect.element(userButton).toBeVisible();

        const userSelect = form.renderRoot.querySelector<HTMLElementTagNameMap["ak-search-select"]>(
            'ak-search-select[name="user"]',
        );

        const groupSelect = form.renderRoot.querySelector<
            HTMLElementTagNameMap["ak-search-select"]
        >('ak-search-select[name="group"]');

        const editor =
            form.renderRoot.querySelector<HTMLElementTagNameMap["ak-code-editor"]>(
                "ak-code-editor#context",
            );

        if (!userSelect || !groupSelect || !editor) throw new Error("Form fields did not render");

        userSelect.select(UserFromJSON({ pk: 42, username: "alice", name: "Alice" }));
        groupSelect.select(GroupFromJSON({ pk: "group-pk", name: "Engineering", roles_obj: [] }));

        await userButton.click();
        await form.updateComplete;

        expect(form.toJSON()).toEqual({
            user: 42,
            group: "group-pk",
            context: SCIM_EXAMPLES[0].context,
        });

        // Simulate an edit in the context editor. Changing the selection must keep it.
        editor.value = { edited: true };
        userSelect.select(UserFromJSON({ pk: 7, username: "bob", name: "Bob" }));
        await form.updateComplete;

        expect(form.toJSON()).toEqual({
            user: 7,
            group: "group-pk",
            context: { edited: true },
        });

        // Choosing the same example again discards the edit.

        await userButton.click();
        await form.updateComplete;

        expect(form.toJSON()).toEqual({
            user: 7,
            group: "group-pk",
            context: SCIM_EXAMPLES[0].context,
        });
    });

    it("clears the examples when switching to a mapping the server offers none for", async () => {
        const examples = vi
            .spyOn(PropertymappingsApi.prototype, "propertymappingsAllTestExamplesList")
            .mockImplementation(async ({ pmUuid }) =>
                pmUuid === "provider-mapping" ? [] : SCIM_EXAMPLES,
            );

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        document.body.append(form);

        await expect
            .element(page.getByRole("button", { name: "SCIM User", exact: true }))
            .toBeVisible();

        form.mapping = PropertyMappingFromJSON({
            pk: "provider-mapping",
            name: "Provider mapping",
            expression: "return {}",
            component: "ak-property-mapping-provider-scim-form",
            verbose_name: "SCIM Provider Mapping",
            verbose_name_plural: "SCIM Provider Mappings",
            meta_model_name: "authentik_providers_scim.scimmapping",
        });

        await expect.poll(() => examples.mock.calls.length).toBe(2);
        await examples.mock.results[1].value;
        await form.updateComplete;

        expect(examples.mock.calls[1]).toEqual([{ pmUuid: "provider-mapping" }]);
        expect(form.renderRoot.querySelector('[role="group"]')).toBeNull();
        expect(form.renderRoot.querySelector("button.pf-c-button.pf-m-secondary")).toBeNull();
    });

    it("fetches the examples again when the mapping changes", async () => {
        const examples = vi
            .spyOn(PropertymappingsApi.prototype, "propertymappingsAllTestExamplesList")
            .mockImplementation(async ({ pmUuid }) =>
                pmUuid === "ldap-mapping"
                    ? [{ name: "Active Directory User", context: { ldap: {}, dn: "cn=user" } }]
                    : SCIM_EXAMPLES,
            );

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        document.body.append(form);

        await expect
            .element(page.getByRole("button", { name: "SCIM User", exact: true }))
            .toBeVisible();

        form.mapping = PropertyMappingFromJSON({
            pk: "ldap-mapping",
            name: "LDAP mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-ldap-form",
            verbose_name: "LDAP Source Property Mapping",
            verbose_name_plural: "LDAP Source Property Mappings",
            meta_model_name: "authentik_sources_ldap.ldapsourcepropertymapping",
        });

        await expect
            .element(page.getByRole("button", { name: "Active Directory User", exact: true }))
            .toBeVisible();

        expect(examples.mock.calls).toEqual([
            [{ pmUuid: "scim-mapping" }],
            [{ pmUuid: "ldap-mapping" }],
        ]);

        expect(form.renderRoot.querySelector("button.pf-c-button.pf-m-secondary")).not.toBeNull();

        expect(
            Array.from(form.renderRoot.querySelectorAll('[role="group"] button'), (button) =>
                button.textContent?.trim(),
            ),
        ).toEqual(["Active Directory User"]);
    });

    it("ignores a late examples response for a mapping that has since been replaced", async () => {
        const scimResponse = Promise.withResolvers<PropertyMappingTestExample[]>();

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsAllTestExamplesList",
        ).mockImplementation(({ pmUuid }) =>
            pmUuid === "scim-mapping"
                ? scimResponse.promise
                : Promise.resolve([
                      { name: "Active Directory User", context: { ldap: {}, dn: "cn=user" } },
                  ]),
        );

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        document.body.append(form);
        await form.updateComplete;

        form.mapping = PropertyMappingFromJSON({
            pk: "ldap-mapping",
            name: "LDAP mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-ldap-form",
            verbose_name: "LDAP Source Property Mapping",
            verbose_name_plural: "LDAP Source Property Mappings",
            meta_model_name: "authentik_sources_ldap.ldapsourcepropertymapping",
        });

        await expect
            .element(page.getByRole("button", { name: "Active Directory User", exact: true }))
            .toBeVisible();

        // The SCIM response lands only now, after the form moved on to the LDAP mapping.
        scimResponse.resolve(SCIM_EXAMPLES);
        await scimResponse.promise;
        await form.updateComplete;

        expect(
            Array.from(form.renderRoot.querySelectorAll('[role="group"] button'), (button) =>
                button.textContent?.trim(),
            ),
        ).toEqual(["Active Directory User"]);
    });

    it("only shows an examples error for the current mapping", async () => {
        const scimResponse = Promise.withResolvers<PropertyMappingTestExample[]>();
        const ldapResponse = Promise.withResolvers<PropertyMappingTestExample[]>();

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsAllTestExamplesList",
        ).mockImplementation(({ pmUuid }) =>
            pmUuid === "scim-mapping" ? scimResponse.promise : ldapResponse.promise,
        );

        const form = new PropertyMappingTestForm();

        form.mapping = PropertyMappingFromJSON({
            pk: "scim-mapping",
            name: "SCIM mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-scim-form",
            verbose_name: "SCIM Source Property Mapping",
            verbose_name_plural: "SCIM Source Property Mappings",
            meta_model_name: "authentik_sources_scim.scimsourcepropertymapping",
        });

        // The error toast needs a root interface and a message container.
        const container = document.createElement("ak-message-container");
        form.id = "interface-root";
        document.body.append(container, form);
        await form.updateComplete;

        form.mapping = PropertyMappingFromJSON({
            pk: "ldap-mapping",
            name: "LDAP mapping",
            expression: "return {}",
            component: "ak-property-mapping-source-ldap-form",
            verbose_name: "LDAP Source Property Mapping",
            verbose_name_plural: "LDAP Source Property Mappings",
            meta_model_name: "authentik_sources_ldap.ldapsourcepropertymapping",
        });

        await form.updateComplete;

        // The replaced mapping's request fails first, then the current one's.
        scimResponse.reject(new Error("SCIM examples failed"));
        ldapResponse.reject(new Error("LDAP examples failed"));

        await expect
            .poll(() => container.messages.map((message) => message.message))
            .toContain("LDAP examples failed");

        expect(container.messages.map((message) => message.message)).toEqual([
            "LDAP examples failed",
        ]);
    });
});
