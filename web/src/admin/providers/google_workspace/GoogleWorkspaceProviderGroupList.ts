import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { SyncObjectForm } from "#components/sync/SyncObjectForm";

import {
    GoogleWorkspaceProviderGroup,
    ProvidersApi,
    ProvidersGoogleWorkspaceSyncObjectCreateRequest,
    SyncObjectModelEnum,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-provider-google-workspace-groups-list")
export class GoogleWorkspaceProviderGroupList extends Table<GoogleWorkspaceProviderGroup> {
    @property({ type: Number })
    providerId?: number;

    expandable = true;

    protected override searchEnabled = true;

    checkbox = true;
    clearOnRefresh = true;

    protected syncGroupListener = (data: ProvidersGoogleWorkspaceSyncObjectCreateRequest) => {
        return aki(ProvidersApi).providersGoogleWorkspaceSyncObjectCreate(data);
    };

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
                    { closedBy: "closerequest" },
                )}
            >
                ${msg("Sync")}
            </button>
            ${super.renderToolbar()}`;
    }

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            verbose-name=${msg("Google Workspace Group", {
                id: "google-workspace.groups.verbose-name.label",
            })}
            verbose-name-plural=${msg("Google Workspace Groups", {
                id: "google-workspace.groups.verbose-name-plural.label",
            })}
            .objects=${this.selectedElements}
            .delete=${(item: GoogleWorkspaceProviderGroup) => {
                return aki(ProvidersApi).providersGoogleWorkspaceGroupsDestroy({
                    id: item.id,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    async apiEndpoint(): Promise<PaginatedResponse<GoogleWorkspaceProviderGroup>> {
        return aki(ProvidersApi).providersGoogleWorkspaceGroupsList({
            ...(await this.defaultEndpointConfig()),
            providerId: this.providerId,
        });
    }

    protected override rowLabel(item: GoogleWorkspaceProviderGroup): string {
        return item.groupObj.name;
    }

    protected columns: TableColumn[] = [
        // ---
        [msg("Name")],
        [msg("ID")],
    ];

    row(item: GoogleWorkspaceProviderGroup): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/groups/${item.groupObj.pk}`)}>
                <div>${item.groupObj.name}</div>
            </a>`,
            html`${item.id}`,
        ];
    }

    renderExpanded(item: GoogleWorkspaceProviderGroup): TemplateResult {
        return html` <pre>${JSON.stringify(item.attributes, null, 4)}</pre>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-google-workspace-groups-list": GoogleWorkspaceProviderGroupList;
    }
}
