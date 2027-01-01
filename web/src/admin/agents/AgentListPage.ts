import "#admin/rbac/ObjectPermissionModal";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import { aki } from "#common/api/client";

import { ModalInvokerButton } from "#elements/dialogs";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, TableColumn, Timestamp } from "#elements/table/Table";
import { TablePage } from "#elements/table/TablePage";
import { SlottedTemplateResult } from "#elements/types";

import { AgentForm } from "#admin/agents/AgentForm";

import { Agent, AgentsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-agent-list")
export class AgentListPage extends TablePage<Agent> {
    public static override verboseName = msg("Agent", { id: "agent.verbose-name.label" });
    public static override verboseNamePlural = msg("Agents", {
        id: "agent.verbose-name-plural.label",
    });

    //#region Properties

    public override checkbox = true;
    public override clearOnRefresh = true;
    public override searchPlaceholder = msg("Search for a agent...");
    public override pageTitle = msg("Agents");
    public override pageDescription = msg(
        "Admin-provisioned delegate identities that access can be requested and granted for, separately from their parent user.",
    );
    public override pageIcon = "pf-icon pf-icon-user";

    public override order = "username";

    protected override searchEnabled = true;

    protected override columns: TableColumn[] = [
        [msg("Name"), "username"],
        [msg("Parent")],
        [msg("Expires"), "expires"],
    ];

    //#endregion

    //#region Event Listeners

    protected dialogDisposeListener = (): void => {
        this.fetch();
    };

    //#endregion

    //#region Data

    protected override async apiEndpoint(): Promise<PaginatedResponse<Agent>> {
        return aki(AgentsApi).agentsAgentsList(await this.defaultEndpointConfig());
    }

    //#endregion

    //#region Render

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .delete=${(item: Agent) => {
                return aki(AgentsApi).agentsAgentsDestroy({
                    id: item.pk,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: Agent): SlottedTemplateResult[] {
        return [
            html`<div>${item.username}</div>
                <small>${item.name}</small>`,
            item.parent
                ? html`<a href=${toAdminInterface(`identity/users/${item.parent.pk}`)}>
                      <div>${item.parent.username}</div>
                      <small>${item.parent.name}</small>
                  </a>`
                : html`<span class="pf-u-color-200">${msg("-")}</span>`,
            item.expiring && item.expires ? Timestamp(item.expires) : msg("Never"),
        ];
    }

    protected override renderObjectCreate(): SlottedTemplateResult {
        return ModalInvokerButton(AgentForm, null, null, {
            closedBy: "closerequest",
            onDispose: this.dialogDisposeListener,
        });
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-agent-list": AgentListPage;
    }
}
