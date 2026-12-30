import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { SyncObjectForm } from "#components/sync/SyncObjectForm";

import {
    ProvidersApi,
    ProvidersScimSyncObjectCreateRequest,
    SCIMProviderGroup,
    SyncObjectModelEnum,
    SyncObjectResult,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-provider-scim-groups-list")
export class SCIMProviderGroupList extends Table<SCIMProviderGroup> {
    //#region Properties

    @property({ type: Number })
    public providerId?: number;

    public override expandable = true;
    public override checkbox = true;
    public override clearOnRefresh = true;

    protected override searchEnabled = true;

    protected override columns: TableColumn[] = [
        // ---
        [msg("Name")],
        [msg("ID")],
    ];

    //#endregion

    //#region Event Listeners

    protected syncGroupListener = (
        data: ProvidersScimSyncObjectCreateRequest,
    ): Promise<SyncObjectResult> => {
        return aki(ProvidersApi).providersScimSyncObjectCreate(data);
    };

    protected dialogDisposeListener = (): void => {
        this.fetch();
    };

    //#endregion

    //#region Data

    protected override async apiEndpoint(): Promise<PaginatedResponse<SCIMProviderGroup>> {
        return aki(ProvidersApi).providersScimGroupsList({
            ...(await this.defaultEndpointConfig()),
            providerId: this.providerId,
        });
    }

    protected override rowLabel(item: SCIMProviderGroup): string {
        return item.groupObj.name;
    }

    //#endregion

    //#region Render

    protected override renderToolbar(): SlottedTemplateResult {
        return html`<button
                type="button"
                aria-haspopup="dialog"
                class="pf-c-button pf-m-primary"
                ${SyncObjectForm.asModalInvoker(
                    {
                        provider: this.providerId,
                        model: SyncObjectModelEnum.AuthentikCoreModelsGroup,
                        sync: this.syncGroupListener,
                        headline: msg("Sync Group"),
                    },
                    {
                        closedBy: "closerequest",
                        onDispose: this.dialogDisposeListener,
                    },
                )}
            >
                ${msg("Sync")}
            </button>
            ${super.renderToolbar()}`;
    }

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            verbose-name=${msg("SCIM Group", { id: "scim.groups.verbose-name.label" })}
            verbose-name-plural=${msg("SCIM Groups", {
                id: "scim.groups.verbose-name-plural.label",
            })}
            .objects=${this.selectedElements}
            .delete=${(item: SCIMProviderGroup) => {
                return aki(ProvidersApi).providersScimGroupsDestroy({
                    id: item.id,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: SCIMProviderGroup): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/groups/${item.groupObj.pk}`)}>
                <div>${item.groupObj.name}</div>
            </a>`,
            html`${item.id}`,
        ];
    }

    protected override renderExpanded(item: SCIMProviderGroup): SlottedTemplateResult {
        return html`<pre>${JSON.stringify(item.attributes, null, 4)}</pre>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-scim-groups-list": SCIMProviderGroupList;
    }
}
