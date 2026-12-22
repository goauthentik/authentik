import "#admin/policies/PolicyTestForm";
import "#elements/ak-label";
import "#admin/policies/ak-policy-wizard";
import "#admin/policies/dummy/DummyPolicyForm";
import "#admin/policies/event_matcher/EventMatcherPolicyForm";
import "#admin/policies/expiry/ExpiryPolicyForm";
import "#admin/policies/expression/ExpressionPolicyForm";
import "#admin/policies/password/PasswordPolicyForm";
import "#admin/policies/reputation/ReputationPolicyForm";
import "#admin/policies/unique_password/UniquePasswordPolicyForm";
import "#admin/rbac/ObjectPermissionModal";
import "#elements/forms/DeleteBulkForm";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { plural } from "#common/ui/locale/plurals";

import { IconEditButtonByTagName, modalInvoker } from "#elements/dialogs";
import { IconPermissionButton } from "#elements/dialogs/components/IconPermissionButton";
import { ConfirmationForm } from "#elements/forms/ConfirmationForm";
import { PaginatedResponse, TableColumn, Timestamp } from "#elements/table/Table";
import { TablePage } from "#elements/table/TablePage";
import { SlottedTemplateResult } from "#elements/types";

import { PolicyWizard } from "#admin/policies/ak-policy-wizard";
import { PolicyTestForm } from "#admin/policies/PolicyTestForm";

import { ModelEnum, PoliciesApi, Policy } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-policy-list")
export class PolicyListPage extends TablePage<Policy> {
    public static override verboseName = msg("Policy", { id: "policies.verbose-name.label" });
    public static override verboseNamePlural = msg("Policies", {
        id: "policies.verbose-name-plural.label",
    });

    protected override searchEnabled = true;

    public override pageTitle = msg("Policies");
    public override pageDescription = msg(
        "Allow users to use Applications based on properties, enforce Password Criteria and selectively apply Stages.",
    );
    public override pageIcon = "pf-icon pf-icon-infrastructure";

    public override searchPlaceholder = msg("Search for a policy by name or type...");

    public override checkbox = true;
    public override clearOnRefresh = true;
    public override order = "name";

    async apiEndpoint(): Promise<PaginatedResponse<Policy>> {
        return aki(PoliciesApi).policiesAllList(await this.defaultEndpointConfig());
    }

    protected columns: TableColumn[] = [
        // ---
        [msg("Name"), "name"],
        [msg("Type")],
        [msg("Last updated"), "last_updated"],
        [msg("Actions")],
    ];

    protected override row(item: Policy): SlottedTemplateResult[] {
        return [
            html`<div>${item.name}</div>
                ${
                    (item.boundTo || 0) > 0
                        ? html`<ak-label status="success" compact>
                              ${plural(item.boundTo, {
                                  one: (formattedCount) =>
                                      msg(str`Assigned to ${formattedCount} object.`, {
                                          id: "policies.bound-to.label.one",
                                      }),
                                  other: (formattedCount) =>
                                      msg(str`Assigned to ${formattedCount} objects.`, {
                                          id: "policies.bound-to.label.other",
                                      }),
                              })}
                          </ak-label>`
                        : html`<ak-label status="warning" compact>
                              ${msg("Warning: Policy is not assigned.")}
                          </ak-label>`
                }`,
            html`${item.verboseName}`,
            Timestamp(item.lastUpdated),
            html`<div class="ak-c-table__actions">
                ${IconEditButtonByTagName(item.component, item.pk)}
                ${IconPermissionButton(item.name, {
                    model: item.metaModelName as ModelEnum,
                    objectPk: item.pk,
                })}

                <button
                    class="pf-c-button pf-m-plain"
                    ${modalInvoker(
                        PolicyTestForm,
                        { policy: item },
                        {
                            closedBy: "closerequest",
                        },
                    )}
                >
                    <pf-tooltip position="top" content=${msg("Test")}>
                        <i class="fas fa-vial" aria-hidden="true"></i>
                    </pf-tooltip>
                </button>
            </div>`,
        ];
    }

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .usedBy=${(item: Policy) => {
                return aki(PoliciesApi).policiesAllUsedByList({
                    policyUuid: item.pk,
                });
            }}
            .delete=${(item: Policy) => {
                return aki(PoliciesApi).policiesAllDestroy({
                    policyUuid: item.pk,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override renderObjectCreate(): SlottedTemplateResult {
        return html`
            <button
                class="pf-c-button pf-m-primary"
                type="button"
                aria-description="${msg("Open the wizard to create a new policy.")}"
                ${PolicyWizard.asModalInvoker()}
            >
                ${msg("New Policy")}
            </button>
        `;
    }

    protected clearCacheListener = () => {
        return aki(PoliciesApi).policiesAllCacheClearCreate();
    };

    protected override renderToolbar(): SlottedTemplateResult {
        return html`${super.renderToolbar()}
            <button
                class="pf-c-button pf-m-secondary"
                type="button"
                aria-haspopup="dialog"
                ${modalInvoker(ConfirmationForm, {
                    headline: msg("Clear Policy cache"),
                    body: html`<p>
                        ${msg(
                            "Are you sure you want to clear the policy cache? This will cause all policies to be re-evaluated on their next usage.",
                        )}
                    </p>`,
                    successMessage: msg("Successfully cleared policy cache"),
                    errorMessage: msg("Failed to delete policy cache"),
                    action: msg("Clear Cache"),
                    onConfirm: this.clearCacheListener,
                })}
            >
                ${msg("Clear cache")}
            </button>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-policy-list": PolicyListPage;
    }
}
