/**
 * @file Provider routes.
 *   Kept free of static imports of the pages it names: the admin route table imports every route
 *   module at boot, and `goauthentik/static-import-allowlist` enforces it.
 */

import { defineRoute, defineRoutes } from "#elements/router/core/define";

import { html } from "lit";

export const ProviderRoutes = defineRoutes({
    list: defineRoute({
        name: "providers",
        path: "/core/providers",
        load: () => import("#admin/providers/ProviderListPage"),
        render: () => html`<ak-provider-list></ak-provider-list>`,
    }),

    // Declared before `view`, whose `:id` would otherwise take "new" for a primary key, and
    // matching a subtree because the wizard's steps are paths below it.
    create: defineRoute({
        name: "provider-create",
        path: "/core/providers/new{/*}?",
        load: () => import("#admin/providers/ProviderWizardPage"),
        render: () => html`<ak-provider-wizard-page></ak-provider-wizard-page>`,
    }),

    // Declared before `view`, whose wildcard tail would otherwise swallow `/edit` and hand it to
    // the view page as a tab name.
    edit: defineRoute({
        name: "provider-edit",
        path: "/core/providers/:id/edit",
        load: () => import("#admin/providers/ProviderEditPage"),
        render: ({ id }) => html`<ak-provider-edit-page provider-id=${id}></ak-provider-edit-page>`,
    }),

    view: defineRoute({
        name: "provider-view",
        path: "/core/providers/:id{/*}?",
        load: () => import("#admin/providers/ProviderViewPage"),
        render: ({ id }) =>
            html`<ak-provider-view .providerID=${Number.parseInt(`${id}`, 10)}></ak-provider-view>`,
    }),
});
