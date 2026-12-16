import { initRouter, resetRouterConfig } from "./config.js";
import { defineRoute, defineRoutes, formatRoutePath, routeTable } from "./define.js";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { html } from "lit";

describe("formatRoutePath", () => {
    it("returns a parameterless path unchanged", () => {
        expect(formatRoutePath("/core/providers")).toBe("/core/providers");
    });

    it("substitutes a named parameter", () => {
        expect(formatRoutePath("/core/providers/:id", { id: 42 })).toBe("/core/providers/42");
    });

    it("substitutes several named parameters", () => {
        expect(formatRoutePath("/flow/:slug/stages/:pk/edit", { slug: "enroll", pk: "abc" })).toBe(
            "/flow/enroll/stages/abc/edit",
        );
    });

    it("drops the optional wildcard group a mounted view owns", () => {
        expect(formatRoutePath("/core/providers/:id{/*}?", { id: 7 })).toBe("/core/providers/7");
    });

    it("drops a bare trailing wildcard", () => {
        expect(formatRoutePath("/administration/system-tasks/*")).toBe(
            "/administration/system-tasks",
        );
    });

    it("percent-encodes a parameter value", () => {
        expect(formatRoutePath("/core/applications/:slug", { slug: "a b/c" })).toBe(
            "/core/applications/a%20b%2Fc",
        );
    });

    it("preserves the interface root", () => {
        expect(formatRoutePath("/")).toBe("/");
    });

    it("throws when a declared parameter is missing", () => {
        expect(() => formatRoutePath("/core/providers/:id", {})).toThrow(/missing parameter "id"/);
    });

    it("throws when a declared parameter is empty", () => {
        expect(() => formatRoutePath("/core/providers/:id", { id: "" })).toThrow(
            /missing parameter "id"/,
        );
    });
});

describe("defineRoutes", () => {
    beforeEach(() => initRouter({ base: "/", interfaceName: "admin" }));
    afterEach(() => resetRouterConfig());

    const Routes = defineRoutes({
        list: defineRoute({
            path: "/flow/stages/invitations",
            render: () => html`<ak-stage-invitation-list></ak-stage-invitation-list>`,
        }),
        edit: defineRoute({
            path: "/flow/stages/invitations/:pk/edit",
            name: "invitation-edit",
            render: ({ pk }) => html`<ak-invitation-form-page pk=${pk}></ak-invitation-form-page>`,
        }),
    });

    it("builds an href for a parameterless route", () => {
        expect(Routes.list.href()).toBe("/if/admin/flow/stages/invitations");
    });

    it("builds an href with path parameters", () => {
        expect(Routes.edit.href({ pk: "abc" })).toBe("/if/admin/flow/stages/invitations/abc/edit");
    });

    it("builds an href with search parameters", () => {
        expect(Routes.list.href(undefined, { page: 2 })).toBe(
            "/if/admin/flow/stages/invitations?page=2",
        );
    });

    it("honors a non-root deployment base", () => {
        initRouter({ base: "/auth/", interfaceName: "admin" });

        expect(Routes.list.href()).toBe("/auth/if/admin/flow/stages/invitations");
    });

    it("targets another interface when the group names one", () => {
        const UserRoutes = defineRoutes(
            { settings: defineRoute({ path: "/settings", render: () => html`` }) },
            { interfaceName: "user" },
        );

        expect(UserRoutes.settings.href()).toBe("/if/user/settings");
    });

    it("defaults a route's name to its key", () => {
        expect(Routes.list.name).toBe("list");
    });

    it("prefers an explicit name over the key", () => {
        expect(Routes.edit.name).toBe("invitation-edit");
    });

    it("matches a pathname against the route", () => {
        expect(Routes.edit.test("/flow/stages/invitations/abc/edit")).toBe(true);
        expect(Routes.edit.test("/flow/stages/invitations")).toBe(false);
    });

    it("compiles each route once", () => {
        expect(Routes.list.route).toBe(Routes.list.route);
    });

    it("collects routes in declaration order", () => {
        expect(routeTable(Routes).map((route) => route.name)).toStrictEqual([
            "list",
            "invitation-edit",
        ]);
    });
});

describe("lazy loading", () => {
    beforeEach(() => initRouter({ base: "/", interfaceName: "admin" }));
    afterEach(() => resetRouterConfig());

    it("does not load the page module until the route resolves", async () => {
        const load = vi.fn(() => Promise.resolve());

        const Routes = defineRoutes({
            detail: defineRoute({
                path: "/core/providers/:id",
                load,
                render: ({ id }) => html`<ak-provider-view provider-id=${id}></ak-provider-view>`,
            }),
        });

        // Building an href, compiling the pattern, and matching must all stay
        // free of the page module.
        expect(Routes.detail.href({ id: 3 })).toBe("/if/admin/core/providers/3");
        expect(Routes.detail.test("/core/providers/3")).toBe(true);
        expect(load).not.toHaveBeenCalled();

        await Routes.detail.route.resolve({ id: "3" });

        expect(load).toHaveBeenCalledOnce();
    });
});

describe("href parameter types", () => {
    beforeEach(() => initRouter({ base: "/", interfaceName: "admin" }));
    afterEach(() => resetRouterConfig());

    const Routes = defineRoutes({
        list: defineRoute({ path: "/core/providers", render: () => html`` }),
        detail: defineRoute({
            path: "/core/providers/:id",
            render: ({ id }) => html`${id}`,
        }),
    });

    // These assertions are checked by `tsc`, not at runtime: a path literal that stops reaching
    // `href` is the failure this guards against, and it is invisible to a value-level test.
    it("requires a declared parameter", () => {
        // @ts-expect-error `id` is declared by the path.
        expect(() => Routes.detail.href()).toThrow();
    });

    it("rejects a parameter the path does not declare", () => {
        // @ts-expect-error `slug` is not declared by the path.
        expect(Routes.detail.href({ id: 1, slug: "x" })).toBe("/if/admin/core/providers/1");
    });

    it("takes no parameters for a path that declares none", () => {
        // @ts-expect-error The path declares no parameters.
        expect(Routes.list.href({ id: 1 })).toBe("/if/admin/core/providers");
    });
});
