import "#admin/rbac/ak-rbac-permission-table";
import "#elements/ak-toggle-group";
import "#elements/chips/Chip";
import "#elements/chips/ChipGroup";
import "#elements/forms/HorizontalFormElement";
import "#elements/forms/Radio";
import "#elements/forms/SearchSelect/index";
import { aki } from "#common/api/client";

import { modalInvoker, TableSelectModal } from "#elements/dialogs";
import { ModelForm } from "#elements/forms/ModelForm";

import { Permission, RbacApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";

interface RolePermissionAssign {
    permissions: string[];
}

@customElement("ak-role-permission-form")
export class RolePermissionForm extends ModelForm<RolePermissionAssign, number> {
    @state()
    protected permissionsToAdd: Permission[] = [];

    @property({ type: String, attribute: "role-uuid" })
    public roleUUID: string | null = null;

    public override reset(): void {
        super.reset();

        this.permissionsToAdd = [];
    }

    protected override loadInstance(): Promise<RolePermissionAssign> {
        throw new Error("Method not implemented.");
    }

    public override getSuccessMessage(): string {
        return msg("Successfully assigned permission.");
    }

    protected override async send(data: RolePermissionAssign) {
        if (!this.roleUUID) {
            return;
        }

        await aki(RbacApi).rbacPermissionsAssignedByRolesAssign({
            uuid: this.roleUUID,
            permissionAssignRequest: {
                permissions: data.permissions,
            },
        });

        this.permissionsToAdd = [];
    }

    #renderPermissionsTable = () => html`<ak-rbac-permission-table></ak-rbac-permission-table>`;

    #confirmPermissions = (permissions: Permission[]) => {
        this.permissionsToAdd = permissions;
    };

    protected override renderForm(): TemplateResult {
        const selectModalProps = {
            headline: msg("Select permissions to assign"),
            renderTable: this.#renderPermissionsTable,
            onConfirm: this.#confirmPermissions,
        };

        return html`<form class="pf-c-form pf-m-horizontal">
            <ak-form-element-horizontal label=${msg("Permissions to add")} name="permissions">
                <div class="pf-c-input-group">
                    <button
                        class="pf-c-button pf-m-control"
                        type="button"
                        aria-haspopup="dialog"
                        aria-label=${msg("Select permissions", {
                            id: "roles.permissions.select.aria-label",
                        })}
                        ${modalInvoker(TableSelectModal, selectModalProps)}
                    >
                        <pf-tooltip position="top" content=${msg("Select permissions")}>
                            <i class="fas fa-plus" aria-hidden="true"></i>
                        </pf-tooltip>
                    </button>

                    <div class="pf-c-form-control">
                        <ak-chip-group
                            ${modalInvoker(TableSelectModal, selectModalProps)}
                            placeholder=${msg("Select one or more permissions...")}
                        >
                            ${this.permissionsToAdd.map((permission) => {
                                return html`<ak-chip
                                    removable
                                    value=${`${permission.appLabel}.${permission.codename}`}
                                    @remove=${() => {
                                        const idx = this.permissionsToAdd.indexOf(permission);
                                        this.permissionsToAdd.splice(idx, 1);
                                        this.requestUpdate();
                                    }}
                                >
                                    ${permission.name}
                                </ak-chip>`;
                            })}
                        </ak-chip-group>
                    </div>
                </div>
            </ak-form-element-horizontal>
        </form>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-role-permission-form": RolePermissionForm;
    }
}
