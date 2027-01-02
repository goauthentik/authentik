import "#admin/applications/entitlements/ApplicationEntitlementForm";
import "#admin/rbac/ObjectPermissionModal";
import "#components/ak-status-label";
import "#elements/Tabs";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";
import { PolicyBindingCheckTarget } from "#common/policies/utils";

import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { renderBoundPoliciesExpansion } from "#admin/policies/renderPolicyBindings";

import { ApplicationEntitlement, CoreApi, ModelEnum } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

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

    row(item: ApplicationEntitlement): SlottedTemplateResult[] {
        return [
            html`${item.name}`,
            html`<ak-forms-modal size=${PFSize.Medium}>
                    <span slot="submit">${msg("Save Changes")}</span>
                    <span slot="header">${msg("Update Entitlement")}</span>
                    <ak-application-entitlement-form
                        slot="form"
                        .instancePk=${item.pbmUuid}
                        targetPk=${ifDefined(this.app)}
                    >
                    </ak-application-entitlement-form>
                    <button slot="trigger" class="pf-c-button pf-m-plain">
                        <pf-tooltip position="top" content=${msg("Edit")}>
                            <i class="fas fa-edit" aria-hidden="true"></i>
                        </pf-tooltip>
                    </button>
                </ak-forms-modal>
                <ak-rbac-object-permission-modal
                    model=${ModelEnum.AuthentikCoreApplicationentitlement}
                    objectPk=${item.pbmUuid}
                >
                </ak-rbac-object-permission-modal>`,
        ];
    }

    renderExpanded(item: ApplicationEntitlement): TemplateResult {
        return renderBoundPoliciesExpansion({
            target: item.pbmUuid,
            allowed: [PolicyBindingCheckTarget.Group, PolicyBindingCheckTarget.User],
            description: msg("These bindings control which users have access to this entitlement."),
            // Entitlements are not evaluated by the policy engine, which records dry-run results.
            hideDryRun: true,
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

    renderToolbar(): TemplateResult {
        return html`<ak-forms-modal size=${PFSize.Medium}>
            <span slot="submit">${msg("Create")}</span>
            <span slot="header">${msg("Create Entitlement")}</span>
            <ak-application-entitlement-form slot="form" targetPk=${ifDefined(this.app)}>
            </ak-application-entitlement-form>
            <button slot="trigger" class="pf-c-button pf-m-primary">
                ${msg("Create entitlement")}
            </button>
        </ak-forms-modal> `;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-roles-list": ApplicationEntitlementsPage;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-entitlements-list": ApplicationEntitlementsPage;
    }
}
