import type { SearchSelect } from "#elements/forms/SearchSelect/ak-search-select";

import { AKNameIDMappingField } from "#admin/providers/components/saml-property-mapping-fields";

import {
    type PaginatedSAMLPropertyMappingList,
    PropertymappingsApi,
    type SAMLPropertyMapping,
} from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

import { render } from "lit";

function mapping(pk: string, name: string): SAMLPropertyMapping {
    return { pk, name, samlName: name } as SAMLPropertyMapping;
}

function page(results: SAMLPropertyMapping[]): PaginatedSAMLPropertyMappingList {
    return {
        results,
        autocomplete: {},
        pagination: {
            next: 0,
            previous: 0,
            count: results.length,
            current: 1,
            totalPages: 1,
            startIndex: 1,
            endIndex: results.length,
        },
    };
}

const firstPage = [
    mapping("00000000-0000-0000-0000-000000000001", "A mapping"),
    mapping("00000000-0000-0000-0000-000000000002", "B mapping"),
];

async function mountNameIDMapping(value: string): Promise<SearchSelect<SAMLPropertyMapping>> {
    const container = document.body.appendChild(document.createElement("div"));

    render(AKNameIDMappingField({ value }), container);

    const element = container.querySelector<SearchSelect<SAMLPropertyMapping>>(
        'ak-search-select[name="nameIdMapping"]',
    )!;

    await element.settled;

    return element;
}

function inputValue(element: SearchSelect<SAMLPropertyMapping>): string {
    return element.renderRoot.querySelector<HTMLInputElement>("input")!.value;
}

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

describe("SAML property mapping fields", () => {
    it("shows the configured mapping when it isn't on the first page", async () => {
        const configured = mapping("00000000-0000-0000-0000-000000000099", "Z mapping");

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsProviderSamlList",
        ).mockResolvedValue(page(firstPage));

        const retrieve = vi
            .spyOn(PropertymappingsApi.prototype, "propertymappingsProviderSamlRetrieve")
            .mockResolvedValue(configured);

        const element = await mountNameIDMapping(configured.pk);

        expect(retrieve).toHaveBeenCalledWith({ pmUuid: configured.pk });
        expect(element.selectedObject).toEqual(configured);
        expect(inputValue(element)).toBe(configured.name);
        expect(element.toJSON()).toBe(configured.pk);
    });

    it("doesn't fetch the configured mapping again when it's on the first page", async () => {
        const [, configured] = firstPage;

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsProviderSamlList",
        ).mockResolvedValue(page(firstPage));

        const retrieve = vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsProviderSamlRetrieve",
        );

        const element = await mountNameIDMapping(configured.pk);

        expect(retrieve).not.toHaveBeenCalled();
        expect(inputValue(element)).toBe(configured.name);
    });

    it("keeps the other mappings when the configured one can't be loaded", async () => {
        const missing = "00000000-0000-0000-0000-000000000098";

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsProviderSamlList",
        ).mockResolvedValue(page(firstPage));

        vi.spyOn(
            PropertymappingsApi.prototype,
            "propertymappingsProviderSamlRetrieve",
        ).mockRejectedValue(new Error("Not found"));

        const element = await mountNameIDMapping(missing);

        expect(element.toJSON()).toBe(missing);
        expect(await element.source!.fetchObjects()).toEqual(firstPage);
    });
});
