import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { LDAPSourceUserForm } from "#admin/sources/ldap/LDAPSourceUserForm";

import { LDAPSource, SourcesApi, UserLDAPSourceConnection } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-source-ldap-users-list")
export class LDAPSourceUserList extends Table<UserLDAPSourceConnection> {
    //#region Properties

    @property({ attribute: false })
    public source?: LDAPSource;

    public override checkbox = true;
    public override clearOnRefresh = true;

    protected override searchEnabled = true;

    protected override get columns(): TableColumn[] {
        return [
            // ---
            [msg("Name")],
            [msg(str`Object Identifier (${this.source?.objectUniquenessField})`)],
        ];
    }

    //#endregion

    //#region Event Listeners

    protected dialogDisposeListener = (): void => {
        this.fetch();
    };

    //#endregion

    //#region Data

    protected override async apiEndpoint(): Promise<PaginatedResponse<UserLDAPSourceConnection>> {
        return aki(SourcesApi).sourcesUserConnectionsLdapList({
            ...(await this.defaultEndpointConfig()),
            sourceSlug: this.source?.slug,
        });
    }

    protected override rowLabel(item: UserLDAPSourceConnection): string {
        return item.userObj.name;
    }

    //#endregion

    //#region Render

    protected override renderToolbar(): SlottedTemplateResult {
        return html`<button
                type="button"
                aria-haspopup="dialog"
                class="pf-c-button pf-m-primary"
                ${LDAPSourceUserForm.asModalInvoker(
                    {
                        source: this.source,
                        headline: msg("Connect User"),
                        submitLabel: msg("Connect"),
                        cancelButtonLabel: msg("Close"),
                    },
                    {
                        closedBy: "closerequest",
                        onDispose: this.dialogDisposeListener,
                    },
                )}
            >
                ${msg("Connect")}
            </button>
            ${super.renderToolbar()}`;
    }

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            verbose-name=${msg("LDAP User", { id: "ldap.users.verbose-name.label" })}
            verbose-name-plural=${msg("LDAP Users", {
                id: "ldap.users.verbose-name-plural.label",
            })}
            .objects=${this.selectedElements}
            .delete=${(item: UserLDAPSourceConnection) => {
                return aki(SourcesApi).sourcesUserConnectionsLdapDestroy({
                    id: item.pk,
                });
            }}
            .metadata=${(item: UserLDAPSourceConnection) => {
                return [
                    { key: msg("User"), value: item.userObj.username },
                    { key: msg("ID"), value: item.identifier },
                ];
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: UserLDAPSourceConnection): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/users/${item.userObj.pk}`)}>
                <div>${item.userObj.username}</div>
                <small>${item.userObj.name}</small>
            </a>`,
            html`<code>${item.identifier}</code>`,
        ];
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-source-ldap-users-list": LDAPSourceUserList;
    }
}
