/**
 * @file Invitation routes.
 *   Kept free of static imports of the pages it names: the admin route table imports every route
 *   module at boot, and `goauthentik/static-import-allowlist` enforces it.
 */

import { defineRoute, defineRoutes } from "#elements/router/core/define";

import { msg } from "@lit/localize";
import { html } from "lit";

export const InvitationRoutes = defineRoutes({
    // A literal sub-route must be declared before the `:pk` sibling that would shadow it.
    list: defineRoute({
        name: "stage-invitations",
        path: "/flow/stages/invitations",
        load: () => import("#admin/stages/invitation/InvitationListPage"),
        render: () => html`<ak-stage-invitation-list></ak-stage-invitation-list>`,
    }),

    create: defineRoute({
        name: "stage-invitation-create",
        path: "/flow/stages/invitations/new",
        load: () => import("#admin/stages/invitation/InvitationFormPage"),
        render: () =>
            html`<ak-invitation-form-page
                page-title=${msg("New invitation", { id: "invitations.create.page-title" })}
            ></ak-invitation-form-page>`,
    }),

    edit: defineRoute({
        name: "stage-invitation-edit",
        path: "/flow/stages/invitations/:pk/edit",
        load: () => import("#admin/stages/invitation/InvitationFormPage"),
        render: ({ pk }) =>
            html`<ak-invitation-form-page
                pk=${pk}
                page-title=${msg("Edit invitation", { id: "invitations.edit.page-title" })}
            ></ak-invitation-form-page>`,
    }),
});
