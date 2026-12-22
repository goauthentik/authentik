import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";
import { formatUserDisplayName } from "#common/users";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { SyncObjectForm } from "#components/sync/SyncObjectForm";

import {
    GoogleWorkspaceProviderUser,
    ProvidersApi,
    ProvidersGoogleWorkspaceSyncObjectCreateRequest,
    SyncObjectModelEnum,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-provider-google-workspace-users-list")
export class GoogleWorkspaceProviderUserList extends Table<GoogleWorkspaceProviderUser> {
    @property({ type: Number })
    providerId?: number;

    protected override searchEnabled = true;

    expandable = true;

    checkbox = true;
    clearOnRefresh = true;

    protected syncUserListener = (data: ProvidersGoogleWorkspaceSyncObjectCreateRequest) => {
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
                        model: SyncObjectModelEnum.AuthentikCoreModelsUser,
                        sync: this.syncUserListener,
                        headline: msg("Sync User"),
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
            verbose-name=${msg("Google Workspace User", {
                id: "google-workspace.users.verbose-name.label",
            })}
            verbose-name-plural=${msg("Google Workspace Users", {
                id: "google-workspace.users.verbose-name-plural.label",
            })}
            .objects=${this.selectedElements}
            .delete=${(item: GoogleWorkspaceProviderUser) => {
                return aki(ProvidersApi).providersGoogleWorkspaceUsersDestroy({
                    id: item.id,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    async apiEndpoint(): Promise<PaginatedResponse<GoogleWorkspaceProviderUser>> {
        return aki(ProvidersApi).providersGoogleWorkspaceUsersList({
            ...(await this.defaultEndpointConfig()),
            providerId: this.providerId,
        });
    }

    protected override rowLabel(item: GoogleWorkspaceProviderUser): string {
        return formatUserDisplayName(item.userObj);
    }

    protected columns: TableColumn[] = [
        // ---
        [msg("Username")],
        [msg("ID")],
    ];

    row(item: GoogleWorkspaceProviderUser): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/users/${item.userObj.pk}`)}>
                <div>${item.userObj.username}</div>
                <small>${item.userObj.name}</small>
            </a>`,
            html`${item.id}`,
        ];
    }

    renderExpanded(item: GoogleWorkspaceProviderUser): TemplateResult {
        return html`<pre>${JSON.stringify(item.attributes, null, 4)}</pre>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-google-workspace-users-list": GoogleWorkspaceProviderUserList;
    }
}
