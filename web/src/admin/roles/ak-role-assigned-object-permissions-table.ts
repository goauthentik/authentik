import "#elements/ak-i";
import "#elements/forms/DeleteBulkForm";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { groupBy } from "#common/utils";

import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { ExtraRoleObjectPermission, ModelEnum, RbacApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-role-assigned-object-permissions-table")
export class RoleAssignedObjectPermissionTable extends Table<ExtraRoleObjectPermission> {
    public static override verboseName = msg("Permission", {
        id: "permissions.verbose-name.label",
    });
    public static override verboseNamePlural = msg("Permissions", {
        id: "permissions.verbose-name-plural.label",
    });

    @property({ type: String, attribute: "role-uuid" })
    public roleUUID: string | null = null;

    protected override searchEnabled = true;

    public override checkbox = true;
    public override clearOnRefresh = true;

    protected override async apiEndpoint(): Promise<PaginatedResponse<ExtraRoleObjectPermission>> {
        return aki(RbacApi).rbacPermissionsRolesList({
            ...(await this.defaultEndpointConfig()),
            uuid: this.roleUUID || "",
        });
    }

    protected override groupBy(
        items: ExtraRoleObjectPermission[],
    ): [string, ExtraRoleObjectPermission[]][] {
        return groupBy(items, (obj) => {
            return obj.appLabelVerbose;
        });
    }

    protected override columns: TableColumn[] = [
        [msg("Model"), "model"],
        [msg("Permission"), ""],
        [msg("Object"), ""],
        [""],
    ];

    protected override renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .metadata=${(item: ExtraRoleObjectPermission) => {
                return [
                    { key: msg("Permission"), value: item.name },
                    { key: msg("Object"), value: item.objectDescription || item.objectPk },
                ];
            }}
            .delete=${(item: ExtraRoleObjectPermission) => {
                return aki(RbacApi).rbacPermissionsAssignedByRolesUnassignPartialUpdate({
                    uuid: this.roleUUID || "",
                    patchedPermissionAssignRequest: {
                        permissions: [`${item.appLabel}.${item.codename}`],
                        objectPk: item.objectPk,
                        model: `${item.appLabel}.${item.model}` as ModelEnum,
                    },
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: ExtraRoleObjectPermission): SlottedTemplateResult[] {
        return [
            html`${item.modelVerbose}`,
            html`${item.name}`,
            html`${
                item.objectDescription
                    ? html`${item.objectDescription}`
                    : html`<pf-tooltip
                          position="top"
                          content=${msg(
                              "Role doesn't have view permission so description cannot be retrieved.",
                          )}
                      >
                          <pre>${item.objectPk}</pre>
                      </pf-tooltip>`
            }`,
            html`<ak-i icon="status.granted" aria-hidden="true"></ak-i>`,
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-role-assigned-object-permissions-table": RoleAssignedObjectPermissionTable;
    }
}
