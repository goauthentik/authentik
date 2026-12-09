import { aki } from "#common/api/client";
import type { PaginatedResponse } from "#common/api/responses";

import type { DataProvider, DualSelectPair } from "#elements/ak-dual-select/types";

import { OutpostTypeEnum, ProvidersApi } from "@goauthentik/api";

import { html } from "lit";

interface ProviderBase {
    pk: number;
    name: string;
    assignedBackchannelApplicationName?: string | null;
    assignedApplicationName?: string | null;
}

const api = () => aki(ProvidersApi);

const providerListArgs = (page: number, search = "") => ({
    ordering: "name",
    applicationIsnull: false,
    pageSize: 20,
    search: search.trim(),
    page,
});

export const dualSelectPairMaker = (item: ProviderBase): DualSelectPair => {
    const label =
        item.assignedBackchannelApplicationName || item.assignedApplicationName || item.name;

    return [
        `${item.pk}`,
        html`<div class="selection-main">${label}</div>
            <div class="selection-desc">${item.name}</div>`,
        label,
    ];
};

const provisionMaker = (results: PaginatedResponse<ProviderBase>) => ({
    pagination: results.pagination,
    options: results.results.map(dualSelectPairMaker),
});

const proxyListFetch = async (page: number, search = "") =>
    provisionMaker(await api().providersProxyList(providerListArgs(page, search)));

const ldapListFetch = async (page: number, search = "") =>
    provisionMaker(await api().providersLdapList(providerListArgs(page, search)));

const radiusListFetch = async (page: number, search = "") =>
    provisionMaker(await api().providersRadiusList(providerListArgs(page, search)));

// Kerberos providers serve a realm, not an application, so they aren't filtered by application.
const kerberosListFetch = async (page: number, search = "") =>
    provisionMaker(
        await api().providersKerberosList({
            ordering: "name",
            pageSize: 20,
            search: search.trim(),
            page,
        }),
    );

const racListProvider = async (page: number, search = "") =>
    provisionMaker(await api().providersRacList(providerListArgs(page, search)));

export function providerProvider(type: OutpostTypeEnum): DataProvider {
    switch (type) {
        case OutpostTypeEnum.Proxy:
            return proxyListFetch;
        case OutpostTypeEnum.Ldap:
            return ldapListFetch;
        case OutpostTypeEnum.Radius:
            return radiusListFetch;
        case OutpostTypeEnum.Rac:
            return racListProvider;
        case OutpostTypeEnum.Kerberos:
            return kerberosListFetch;
        default:
            throw new Error(`Unrecognized OutputType: ${type}`);
    }
}
