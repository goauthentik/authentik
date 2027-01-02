import "#admin/groups/ak-group-form";
import "#admin/policies/PolicyBindingForm";
import "#admin/policies/ak-policy-wizard";
import "#admin/rbac/ObjectPermissionModal";
import "#admin/users/UserForm";
import "#components/ak-status-label";
import "#elements/Tabs";
import "#elements/ak-label";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { PolicyBindingCheckTarget, PolicyBindingCheckTargetToLabel } from "#common/policies/utils";

import { IconEditButton, IconEditButtonByTagName, modalInvoker } from "#elements/dialogs";
import { IconPermissionButton } from "#elements/dialogs/components/IconPermissionButton";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn, Timestamp } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";
import { StrictUnsafe } from "#elements/utils/unsafe";

import { GroupForm } from "#admin/groups/ak-group-form";
import { PolicyWizard } from "#admin/policies/ak-policy-wizard";
import { PolicyBindingForm, PolicyBindingNotice } from "#admin/policies/PolicyBindingForm";
import { policyEngineModes } from "#admin/policies/PolicyEngineModes";
import { UserForm } from "#admin/users/UserForm";

import { EventActions, ModelEnum, PoliciesApi, PolicyBinding } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { css, CSSResult, html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";

export function getPolicyUserGroupRowLabel(item: PolicyBinding): string {
    if (item.policy) {
        return msg(str`Policy ${item.policyObj?.name}`);
    } else if (item.group) {
        return msg(str`Group ${item.groupObj?.name}`);
    } else if (item.user) {
        return msg(str`User ${item.userObj?.name || item.userObj?.username}`);
    }

    return msg("-");
}

export function getPolicyUserGroupRow(item: PolicyBinding): SlottedTemplateResult {
    const label = getPolicyUserGroupRowLabel(item);

    if (item.user) {
        return html` <a href=${toAdminInterface(`identity/users/${item.user}`)}> ${label} </a> `;
    }

    if (item.group) {
        return html` <a href=${toAdminInterface(`identity/groups/${item.group}`)}> ${label} </a> `;
    }

    return html`${label}`;
}

export const defaultAllowedTypes = [
    PolicyBindingCheckTarget.Policy,
    PolicyBindingCheckTarget.Group,
    PolicyBindingCheckTarget.User,
];

@customElement("ak-bound-policies-list")
export class BoundPoliciesList<T extends PolicyBinding = PolicyBinding> extends Table<T> {
    public static override verboseName = msg("Policy binding", {
        id: "policy-bindings.verbose-name.label",
    });
    public static override verboseNamePlural = msg("Policy bindings", {
        id: "policy-bindings.verbose-name-plural.label",
    });

    public static styles: CSSResult[] = [
        ...super.styles,
        css`
            /* Align policy engine description to left padding of the card title */
            .policy-desc {
                padding-left: var(--pf-global--spacer--lg);
            }
        `,
    ];

    @property({ type: String })
    public target: string | null = null;

    @property({ type: String })
    public policyEngineMode: string = "";

    @property({ type: Array })
    public allowedTypes: PolicyBindingCheckTarget[] = defaultAllowedTypes;

    @property({ type: Array })
    public typeNotices: PolicyBindingNotice[] = [];

    @property({ type: Boolean, attribute: "no-wizard" })
    public noWizard = false;

    /**
     * Hide the dry-run switch and results link for targets that don't record dry-run results.
     */
    @property({ type: Boolean, attribute: "hide-dry-run" })
    public hideDryRun = false;

    public override checkbox = true;
    public override clearOnRefresh = true;

    public override order = "order";

    protected bindingEditForm = "ak-policy-binding-form";

    get allowedTypesLabel(): string {
        return this.allowedTypes.map((ct) => PolicyBindingCheckTargetToLabel(ct)).join(" / ");
    }

    protected override async apiEndpoint(): Promise<PaginatedResponse<T>> {
        return aki(PoliciesApi).policiesBindingsList({
            ...(await this.defaultEndpointConfig()),
            target: this.target || "",
        }) as Promise<PaginatedResponse<T>>;
    }

    protected override rowLabel(item: PolicyBinding): string | null {
        return item.order?.toString() ?? null;
    }

    protected override columns: TableColumn[] = [
        [msg("Order"), "order"],
        [this.allowedTypesLabel],
        [msg("Enabled"), "enabled"],
        [msg("Mode", { id: "policies.bindings.mode.label" })],
        [msg("Expiring"), "expires"],
        [msg("Timeout"), "timeout"],
        [msg("Actions"), null, msg("Row Actions")],
    ];

    protected getObjectEditButton(item: PolicyBinding): SlottedTemplateResult {
        if (item.policyObj) {
            return IconEditButtonByTagName(item.policyObj.component, item.policyObj.pk);
        }

        if (item.groupObj) {
            return IconEditButton(GroupForm, item.groupObj.pk);
        }

        if (item.userObj) {
            return IconEditButton(UserForm, item.userObj.pk);
        }

        return null;
    }

    protected renderDryRunEventsButton(item: PolicyBinding): SlottedTemplateResult {
        if (!item.dryRun || this.hideDryRun) {
            return nothing;
        }

        const bindingUuid = item.pk.replaceAll("-", "");

        // prettier-ignore
        const akqlQuery =
            `action = "${EventActions.PolicyExecution}" and context.dry_run = True and context.binding.pk = "${bindingUuid}"`;

        const label = msg("View dry-run results", {
            id: "policies.bindings.dry-run.view-results.label",
        });

        return html`<a
            class="pf-c-button pf-m-plain"
            aria-label=${label}
            href=${toAdminInterface("events/log", { q: akqlQuery })}
        >
            <pf-tooltip position="top" content=${label}>
                <i class="fas fa-vial" aria-hidden="true"></i>
            </pf-tooltip>
        </a>`;
    }

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-spinner-button .callAction=${this.refreshListener} class="pf-m-secondary">
                ${msg("Refresh")}</ak-spinner-button
            ><ak-forms-delete-bulk
                .objects=${this.selectedElements}
                .metadata=${(item: PolicyBinding) => {
                    return [
                        { key: msg("Order"), value: item.order.toString() },
                        {
                            key: this.allowedTypesLabel,
                            value: getPolicyUserGroupRowLabel(item),
                        },
                    ];
                }}
                .usedBy=${(item: PolicyBinding) => {
                    return aki(PoliciesApi).policiesBindingsUsedByList({
                        policyBindingUuid: item.pk,
                    });
                }}
                .delete=${(item: PolicyBinding) => {
                    return aki(PoliciesApi).policiesBindingsDestroy({
                        policyBindingUuid: item.pk,
                    });
                }}
            >
                <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                    ${msg("Delete")}
                </button>
            </ak-forms-delete-bulk>`;
    }

    protected renderNewPolicyButton(): SlottedTemplateResult {
        if (this.noWizard || !this.allowedTypes.includes(PolicyBindingCheckTarget.Policy)) {
            return html`<button
                type="button"
                class="pf-c-button pf-m-primary"
                ${modalInvoker(() => {
                    return StrictUnsafe<PolicyBindingForm>(this.bindingEditForm, {
                        allowedTypes: this.allowedTypes,
                        typeNotices: this.typeNotices,
                        hideDryRun: this.hideDryRun,
                        targetPk: this.target || "",
                    });
                })}
            >
                ${msg("Bind existing group/user")}
            </button>`;
        }

        return html`<button
            class="pf-c-button pf-m-primary"
            type="button"
            aria-description="${msg("Open the wizard to create a new policy.")}"
            ${modalInvoker(PolicyWizard, {
                showBindingPage: true,
                bindingTarget: this.target,
            })}
        >
            ${msg("Create or bind...")}
        </button>`;
    }

    protected override row(item: PolicyBinding): SlottedTemplateResult[] {
        return [
            html`<pre>${item.order}</pre>`,
            html`${getPolicyUserGroupRow(item)}`,
            html`<ak-status-label type="warning" ?good=${item.enabled}></ak-status-label>`,
            item.dryRun
                ? html`<ak-label color="blue" icon="fa-vial">
                      ${msg("Dry-run", { id: "policies.bindings.dry-run.label" })}
                  </ak-label>`
                : html`<ak-label icon="fa-shield-alt">
                      ${msg("Enforced", { id: "policies.bindings.enforced.label" })}
                  </ak-label>`,
            item.expiring ? Timestamp(item.expires) : "-",
            html`${item.timeout}`,
            html`<div class="ak-c-table__actions">
                ${this.getObjectEditButton(item)}
                ${IconEditButtonByTagName(this.bindingEditForm, item.pk, null, {
                    modalProps: {
                        // @ts-expect-error Attribute passthrough does not handle generics well
                        allowedTypes: this.allowedTypes,
                        typeNotices: this.typeNotices,
                        hideDryRun: this.hideDryRun,
                        targetPk: this.target || "",
                    },
                    iconName: "fa-link",
                })}
                ${IconPermissionButton(getPolicyUserGroupRowLabel(item), {
                    model: ModelEnum.AuthentikPoliciesPolicybinding,
                    objectPk: item.pk,
                })}
                ${this.renderDryRunEventsButton(item)}
            </div>`,
        ];
    }

    protected override renderEmpty(): SlottedTemplateResult {
        return super.renderEmpty(
            html`<ak-empty-state icon="pf-icon-module"
                ><span>${msg("No Policies bound.")}</span>
                <div slot="body">${msg("No policies are currently bound to this object.")}</div>
                <div class="pf-c-form__group pf-m-action" slot="primary">
                    <legend class="sr-only">${msg("Policy actions")}</legend>
                    ${this.renderNewPolicyButton()}
                </div>
            </ak-empty-state>`,
        );
    }

    renderToolbar(): SlottedTemplateResult {
        return this.renderNewPolicyButton();
    }

    renderPolicyEngineMode() {
        const policyEngineMode = policyEngineModes.find(
            (pem) => pem.value === this.policyEngineMode,
        );

        if (policyEngineMode === undefined) {
            return nothing;
        }

        return html`${
                this.findSlotted("description")
                    ? html`<p class="policy-desc">
                          <slot name="description"></slot>
                      </p>`
                    : nothing
            }
            <p class="policy-desc">
                ${msg(str`The currently selected policy engine mode is ${policyEngineMode.label}:`)}
                ${policyEngineMode.description}
            </p>`;
    }

    renderToolbarContainer(): SlottedTemplateResult {
        return html`${this.renderPolicyEngineMode()} ${super.renderToolbarContainer()}`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-bound-policies-list": BoundPoliciesList;
    }
}
