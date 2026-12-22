import "#admin/applications/entitlements/ApplicationEntitlementForm";
import "#admin/rbac/ObjectPermissionModal";
import "#components/ak-status-label";
import "#elements/Tabs";
import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";
import { PolicyBindingCheckTarget } from "#common/policies/utils";

import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { ApplicationEntitlementForm } from "#admin/applications/entitlements/ApplicationEntitlementForm";
import { renderBoundPoliciesExpansion } from "#admin/policies/renderPolicyBindings";

import { ApplicationEntitlement, CoreApi, ModelEnum } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-application-entitlements-list")
export class ApplicationEntitlementsPage extends Table<ApplicationEntitlement> {
    public static override verboseName = msg("Application entitlement", {
        id: "application-entitlements.verbose-name.label",
    });
    public static override verboseNamePlural = msg("Application entitlements", {
        id: "application-entitlements.verbose-name-plural.label",
    });

    @property()
    app?: string;

    checkbox = true;
    clearOnRefresh = true;
    expandable = true;

    order = "order";

    protected override searchEnabled = true;

    async apiEndpoint(): Promise<PaginatedResponse<ApplicationEntitlement>> {
        return aki(CoreApi).coreApplicationEntitlementsList({
            ...(await this.defaultEndpointConfig()),
            app: this.app || "",
        });
    }

    protected columns: TableColumn[] = [
        // ---
        [msg("Name"), "name"],
        [msg("Actions"), null, msg("Row Actions")],
    ];

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .usedBy=${(item: ApplicationEntitlement) => {
                return aki(CoreApi).coreApplicationEntitlementsUsedByList({
                    pbmUuid: item.pbmUuid || "",
                });
            }}
            .delete=${(item: ApplicationEntitlement) => {
                return aki(CoreApi).coreApplicationEntitlementsDestroy({
                    pbmUuid: item.pbmUuid || "",
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: ApplicationEntitlement): SlottedTemplateResult[] {
        return [
            html`${item.name}`,
            html`<button
                    type="button"
                    aria-haspopup="dialog"
                    aria-label=${msg("Edit")}
                    class="pf-c-button pf-m-plain"
                    ${ApplicationEntitlementForm.asInstanceInvoker(item.pbmUuid, {
                        targetPk: this.app,
                        headline: msg("Update Entitlement"),
                    })}
                >
                    <pf-tooltip position="top" content=${msg("Edit")}>
                        <i class="fas fa-edit" aria-hidden="true"></i>
                    </pf-tooltip>
                </button>
                <ak-rbac-object-permission-modal
                    model=${ModelEnum.AuthentikCoreApplicationentitlement}
                    objectPk=${item.pbmUuid}
                >
                </ak-rbac-object-permission-modal>`,
        ];
    }

    protected override renderExpanded(item: ApplicationEntitlement): SlottedTemplateResult {
        return renderBoundPoliciesExpansion({
            target: item.pbmUuid,
            allowed: [PolicyBindingCheckTarget.Group, PolicyBindingCheckTarget.User],
            description: msg("These bindings control which users have access to this entitlement."),
        });
    }

    protected override renderEmpty(): SlottedTemplateResult {
        return super.renderEmpty(
            html`<ak-empty-state icon="pf-icon-module"
                ><span>${msg("No app entitlements created.")}</span>

                <div slot="body">
                    ${msg(
                        "This application does currently not have any application entitlements defined.",
                    )}
                </div>
                <div slot="primary"></div>
            </ak-empty-state>`,
        );
    }

    protected override renderToolbar(): SlottedTemplateResult {
        return html`<button
            type="button"
            aria-haspopup="dialog"
            class="pf-c-button pf-m-primary"
            ${ApplicationEntitlementForm.asModalInvoker({
                targetPk: this.app,
                headline: msg("Create Entitlement"),
            })}
        >
            ${msg("Create entitlement")}
        </button>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-roles-list": ApplicationEntitlementsPage;
        "ak-application-entitlements-list": ApplicationEntitlementsPage;
    }
}
