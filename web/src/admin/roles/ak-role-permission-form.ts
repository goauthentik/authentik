import "#admin/rbac/ak-rbac-permission-table";
import "#elements/chips/Chip";
import "#elements/chips/ChipGroup";
import "#elements/forms/HorizontalFormElement";
import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { modalInvoker, TableSelectModal } from "#elements/dialogs";
import { ModelForm } from "#elements/forms/ModelForm";
import { SlottedTemplateResult } from "#elements/types";

import { Permission, RbacApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property, state } from "lit/decorators.js";

interface RolePermissionAssign {
    permissions: string[];
}

@customElement("ak-role-permission-form")
export class RolePermissionForm extends ModelForm<RolePermissionAssign, number> {
    //#region Properties

    public override size: PFSize = PFSize.Small;

    @property({ type: String, attribute: "role-uuid" })
    public roleUUID: string | null = null;

    @state()
    protected permissionsToAdd: Permission[] = [];

    //#endregion

    //#region Event Listeners

    protected confirmPermissionsListener = (permissions: Permission[]): void => {
        this.permissionsToAdd = permissions;
    };

    //#endregion

    //#region Form Lifecycle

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

    //#endregion

    //#region Render

    protected renderPermissionsTable = (): SlottedTemplateResult => {
        return html`<ak-rbac-permission-table></ak-rbac-permission-table>`;
    };

    protected override renderForm(): SlottedTemplateResult {
        const selectModalProps = {
            headline: msg("Select permissions to assign"),
            renderTable: this.renderPermissionsTable,
            onConfirm: this.confirmPermissionsListener,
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
                                        this.permissionsToAdd = this.permissionsToAdd.filter(
                                            (item) => item !== permission,
                                        );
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

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-role-permission-form": RolePermissionForm;
    }
}
