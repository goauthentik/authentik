import { providerProvider } from "#admin/outposts/list-fetchers";

import { OutpostTypeEnum } from "@goauthentik/api";

import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
    providersKerberosList: vi.fn().mockResolvedValue({ pagination: {}, results: [] }),
    providersProxyList: vi.fn().mockResolvedValue({ pagination: {}, results: [] }),
}));

// The fetchers reach the network through aki(); stub the client at the module boundary.
vi.mock("#common/api/client", () => ({ aki: () => api }));

beforeEach(() => {
    vi.clearAllMocks();
});

describe("providerProvider", () => {
    describe("Kerberos", () => {
        it("lists Kerberos providers without an application filter", async () => {
            const fetchProviders = providerProvider(OutpostTypeEnum.Kerberos);

            await fetchProviders(1);

            expect(api.providersKerberosList).toHaveBeenCalledTimes(1);

            const [args] = api.providersKerberosList.mock.calls[0] ?? [];

            // A realm isn't bound to an application, so the list must not filter by one.
            expect(args).not.toHaveProperty("application");
            expect(args).not.toHaveProperty("applicationIsnull");
        });

        it("passes the page and the trimmed search to the Kerberos endpoint", async () => {
            const fetchProviders = providerProvider(OutpostTypeEnum.Kerberos);

            await fetchProviders(3, "  EXAMPLE.COM  ");

            expect(api.providersKerberosList.mock.calls[0]?.[0]).toEqual({
                ordering: "name",
                pageSize: 20,
                search: "EXAMPLE.COM",
                page: 3,
            });
        });

        it("keeps filtering the other outpost types by application", async () => {
            const fetchProviders = providerProvider(OutpostTypeEnum.Proxy);

            await fetchProviders(1);

            expect(api.providersProxyList.mock.calls[0]?.[0]).toMatchObject({
                applicationIsnull: false,
            });
        });
    });
});
