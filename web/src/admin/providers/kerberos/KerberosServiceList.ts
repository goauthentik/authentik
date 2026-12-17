import "#admin/policies/BoundPoliciesList";
import "#admin/providers/kerberos/KerberosServiceForm";
import "#admin/rbac/ObjectPermissionModal";
import "#elements/Label";
import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";
import { plural } from "#common/ui/locale/plurals";

import { IconEditButton, ModalInvokerButton } from "#elements/dialogs";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { renderBoundPoliciesExpansion } from "#admin/policies/renderPolicyBindings";
import { KerberosServiceForm } from "#admin/providers/kerberos/KerberosServiceForm";

import { KerberosService, ModelEnum, ProvidersApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";

/**
 * How many bindings a service has. Zero is a warning: a service with no bindings denies
 * everyone, unlike an application.
 */
export function renderBindingCount(count: number): SlottedTemplateResult {
    if (count === 0) {
        return html`<ak-label status="warning" compact>
            ${msg("None: denies everyone", {
                id: "providers.kerberos.services.bindings.none",
            })}
        </ak-label>`;
    }

    return plural(count, {
        one: (formattedCount) =>
            msg(str`${formattedCount} binding`, {
                id: "providers.kerberos.services.bindings.one",
            }),
        other: (formattedCount) =>
            msg(str`${formattedCount} bindings`, {
                id: "providers.kerberos.services.bindings.other",
            }),
    });
}

/**
 * The services registered on one Kerberos provider. Each row expands to the bindings that
 * decide who may get tickets for it.
 */
@customElement("ak-provider-kerberos-service-list")
export class KerberosServiceList extends Table<KerberosService> {
    public static override verboseName = msg("Service", {
        id: "providers.kerberos.services.list.verbose-name",
    });

    public static override verboseNamePlural = msg("Services", {
        id: "providers.kerberos.services.list.verbose-name-plural",
    });

    public override checkbox = true;
    public override clearOnRefresh = true;
    public override expandable = true;

    public override order = "name";

    protected override searchEnabled = true;

    @property({ type: Number, attribute: "provider-pk" })
    public providerPk: number | null = null;

    @property({ type: String })
    public realm: string | null = null;

    #api = aki(ProvidersApi);

    protected override async apiEndpoint(): Promise<PaginatedResponse<KerberosService>> {
        return this.#api.providersKerberosServicesList({
            ...(await this.defaultEndpointConfig()),
            provider: this.providerPk ?? undefined,
        });
    }

    protected override rowLabel(item: KerberosService): string {
        return item.name;
    }

    protected override columns: TableColumn[] = [
        [msg("Name", { id: "providers.kerberos.services.field.name.label" }), "name"],
        [
            msg("Service principal", { id: "providers.kerberos.services.field.principal.label" }),
            "principal",
        ],
        [msg("Bindings", { id: "providers.kerberos.services.column.bindings" })],
        [msg("Actions", { id: "common.table.actions" }), null, msg("Row Actions")],
    ];

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .metadata=${(item: KerberosService) => [
                {
                    key: msg("Service principal", {
                        id: "providers.kerberos.services.field.principal.label",
                    }),
                    value: item.fullPrincipal,
                },
            ]}
            .usedBy=${(item: KerberosService) =>
                this.#api.providersKerberosServicesUsedByList({ pbmUuid: item.pk })}
            .delete=${(item: KerberosService) =>
                this.#api.providersKerberosServicesDestroy({ pbmUuid: item.pk })}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete", { id: "common.actions.delete" })}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: KerberosService): SlottedTemplateResult[] {
        return [
            item.name,
            html`<code>${item.fullPrincipal}</code>`,
            renderBindingCount(item.bindingCount),
            html`<div class="ak-c-table__actions">
                ${IconEditButton(KerberosServiceForm, item.pk, item.name, {
                    modalProps: { realm: this.realm },
                })}
                <ak-rbac-object-permission-modal
                    model=${ModelEnum.AuthentikProvidersKerberosKerberosservice}
                    objectPk=${item.pk}
                >
                </ak-rbac-object-permission-modal>
            </div>`,
        ];
    }

    protected override renderExpanded(item: KerberosService): SlottedTemplateResult {
        const principal = item.fullPrincipal;

        return renderBoundPoliciesExpansion({
            target: item.pk,
            mode: item.policyEngineMode,
            description: html`${msg(
                str`These bindings decide which users may get tickets for ${principal}. With no bindings, nobody can. If a policy can't be evaluated, the ticket is denied, even when the binding's failure result is set to pass.`,
                { id: "providers.kerberos.services.bindings.description" },
            )}`,
        });
    }

    protected override renderObjectCreate(): SlottedTemplateResult {
        if (this.providerPk === null) {
            return nothing;
        }

        return ModalInvokerButton(KerberosServiceForm, {
            providerPk: this.providerPk,
            realm: this.realm,
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-kerberos-service-list": KerberosServiceList;
    }
}
