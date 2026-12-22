import "#elements/forms/DeleteBulkForm";
import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { LDAPSourceGroupForm } from "#admin/sources/ldap/LDAPSourceGroupForm";

import { GroupLDAPSourceConnection, LDAPSource, SourcesApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-source-ldap-groups-list")
export class LDAPSourceGroupList extends Table<GroupLDAPSourceConnection> {
    @property({ attribute: false })
    source?: LDAPSource;

    protected override searchEnabled = true;

    checkbox = true;
    clearOnRefresh = true;

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            verbose-name=${msg("LDAP Group", { id: "ldap.groups.verbose-name.label" })}
            verbose-name-plural=${msg("LDAP Groups", {
                id: "ldap.groups.verbose-name-plural.label",
            })}
            .objects=${this.selectedElements}
            .delete=${(item: GroupLDAPSourceConnection) => {
                return aki(SourcesApi).sourcesGroupConnectionsLdapDestroy({
                    id: item.pk,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override renderToolbar(): SlottedTemplateResult {
        return html`<button
                type="button"
                aria-haspopup="dialog"
                class="pf-c-button pf-m-primary"
                ${LDAPSourceGroupForm.asModalInvoker(
                    {
                        source: this.source,
                        headline: msg("Connect Group"),
                        submitLabel: msg("Connect"),
                        cancelButtonLabel: msg("Close"),
                    },
                    { closedBy: "closerequest" },
                )}
            >
                ${msg("Connect")}
            </button>
            ${super.renderToolbar()}`;
    }

    async apiEndpoint(): Promise<PaginatedResponse<GroupLDAPSourceConnection>> {
        return aki(SourcesApi).sourcesGroupConnectionsLdapList({
            ...(await this.defaultEndpointConfig()),
            sourceSlug: this.source?.slug,
        });
    }

    protected override rowLabel(item: GroupLDAPSourceConnection): string {
        return item.groupObj.name;
    }

    get columns(): TableColumn[] {
        return [
            // ---
            [msg("Name")],
            [msg(str`Object Identifier (${this.source?.objectUniquenessField})`)],
        ];
    }

    row(item: GroupLDAPSourceConnection): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/groups/${item.groupObj.pk}`)}>
                <div>${item.groupObj.name}</div>
            </a>`,
            html`<code>${item.identifier}</code>`,
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-source-ldap-groups-list": LDAPSourceGroupList;
    }
}
