import { ProviderRoutes } from "./provider.routes.js";

import { initRouter, resetRouterConfig } from "#elements/router/core/config";
import { routeTable } from "#elements/router/core/define";
import { matchRoute } from "#elements/router/core/matcher";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

describe("provider routes", () => {
    beforeEach(() => initRouter({ base: "/", interfaceName: "admin" }));
    afterEach(() => resetRouterConfig());

    const table = routeTable(ProviderRoutes);

    const match = (pathname: string) => matchRoute(pathname, table);

    it("matches the list", () => {
        expect(match("/core/providers")?.route.name).toBe("providers");
    });

    it("matches a provider's view page", () => {
        expect(match("/core/providers/3")?.route.name).toBe("provider-view");
    });

    it("leaves the view page's tab tail to the view page", () => {
        expect(match("/core/providers/3/preview")?.route.name).toBe("provider-view");
    });

    // The view route matches a subtree, so a literal sibling only wins by being declared first.
    it("matches the edit page rather than treating /edit as a tab", () => {
        const matched = match("/core/providers/3/edit");

        expect(matched?.route.name).toBe("provider-edit");
        expect(matched?.parameters.id).toBe("3");
    });

    it("builds hrefs from the descriptors", () => {
        expect(ProviderRoutes.edit.href({ id: 3 })).toBe("/if/admin/core/providers/3/edit");
        expect(ProviderRoutes.view.href({ id: 3 })).toBe("/if/admin/core/providers/3");
    });
});
