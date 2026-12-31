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
    SyncObjectResult,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-provider-google-workspace-users-list")
export class GoogleWorkspaceProviderUserList extends Table<GoogleWorkspaceProviderUser> {
    //#region Properties

    @property({ type: Number })
    public providerId?: number;

    public override expandable = true;
    public override checkbox = true;
    public override clearOnRefresh = true;

    protected override searchEnabled = true;

    protected override columns: TableColumn[] = [
        // ---
        [msg("Username")],
        [msg("ID")],
    ];

    //#endregion

    //#region Event Listeners

    protected syncUserListener = (
        data: ProvidersGoogleWorkspaceSyncObjectCreateRequest,
    ): Promise<SyncObjectResult> => {
        return aki(ProvidersApi).providersGoogleWorkspaceSyncObjectCreate(data);
    };

    protected dialogDisposeListener = (): void => {
        this.fetch();
    };

    //#endregion

    //#region Data

    protected override async apiEndpoint(): Promise<
        PaginatedResponse<GoogleWorkspaceProviderUser>
    > {
        return aki(ProvidersApi).providersGoogleWorkspaceUsersList({
            ...(await this.defaultEndpointConfig()),
            providerId: this.providerId,
        });
    }

    protected override rowLabel(item: GoogleWorkspaceProviderUser): string {
        return formatUserDisplayName(item.userObj);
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
                        model: SyncObjectModelEnum.AuthentikCoreModelsUser,
                        sync: this.syncUserListener,
                        headline: msg("Sync User"),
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

    protected override row(item: GoogleWorkspaceProviderUser): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/users/${item.userObj.pk}`)}>
                <div>${item.userObj.username}</div>
                <small>${item.userObj.name}</small>
            </a>`,
            html`${item.id}`,
        ];
    }

    protected override renderExpanded(item: GoogleWorkspaceProviderUser): SlottedTemplateResult {
        return html`<pre>${JSON.stringify(item.attributes, null, 4)}</pre>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-google-workspace-users-list": GoogleWorkspaceProviderUserList;
    }
}
