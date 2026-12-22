import "#elements/forms/DeleteBulkForm";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { formatElapsedTime } from "#common/temporal";

import { IconTokenCopyButton } from "#elements/buttons/IconTokenCopyButton";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { UserAgentForm } from "#user/agents/UserAgentForm";

import { Agent, AgentsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-user-agent-list")
export class UserAgentList extends Table<Agent> {
    public static override verboseName = msg("Agent", { id: "agent.verbose-name.label" });
    public static override verboseNamePlural = msg("Agents", {
        id: "agent.verbose-name-plural.label",
    });

    protected override searchEnabled = true;

    public override checkbox = true;
    public override clearOnRefresh = true;

    public override order = "username";

    public override label = msg("Agents", { id: "agent.verbose-name-plural.label" });
    protected override emptyStateMessage = msg("No agents.", { id: "agent.list.empty" });

    async apiEndpoint(): Promise<PaginatedResponse<Agent>> {
        // The API scopes this to agents the current user owns (via `owner_field`).
        return aki(AgentsApi).agentsAgentsList(await this.defaultEndpointConfig());
    }

    protected columns: TableColumn[] = [
        [msg("Name", { id: "agent.column.name" }), "username"],
        [msg("Expires", { id: "agent.column.expires" }), "expires"],
        [msg("Actions", { id: "agent.column.actions" }), null, msg("Row Actions")],
    ];

    protected override rowLabel(item: Agent): string | null {
        return item.name || item.username;
    }

    protected dialogDisposeListener = (): void => {
        this.fetch();
    };

    protected override renderToolbar(): SlottedTemplateResult {
        return html`
            <button
                type="button"
                aria-haspopup="dialog"
                class="pf-c-button pf-m-primary"
                ${UserAgentForm.asModalInvoker(
                    {
                        headline: msg("Create Agent", { id: "agent.create.header" }),
                        submitLabel: msg("Create", { id: "agent.create.submit" }),
                        cancelButtonLabel: msg("Close", { id: "agent.form.close.label" }),
                    },
                    {
                        closedBy: "closerequest",
                        onDispose: this.dialogDisposeListener,
                    },
                )}
            >
                ${msg("Create Agent", { id: "agent.create.trigger" })}
            </button>
            ${super.renderToolbar()}
        `;
    }

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .metadata=${(item: Agent) => [
                {
                    key: msg("Name", { id: "agent.column.name" }),
                    value: item.name || item.username,
                },
            ]}
            .delete=${(item: Agent) =>
                aki(AgentsApi).agentsAgentsDestroy({
                    id: item.pk,
                })}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete", { id: "agent.delete.trigger" })}
            </button>
        </ak-forms-delete-bulk>`;
    }

    row(item: Agent): SlottedTemplateResult[] {
        return [
            html`<div>${item.name || item.username}</div>
                <small class="pf-m-monospace">${item.username}</small>`,
            item.expiring && item.expires
                ? html`<pf-tooltip position="top" .content=${item.expires.toLocaleString()}>
                      ${formatElapsedTime(item.expires)}
                  </pf-tooltip>`
                : html`${msg("-", { id: "agent.expires.never" })}`,
            html`${IconTokenCopyButton(item.tokenIdentifier)}
                <ak-forms-delete-bulk
                    .objects=${[item]}
                    .delete=${(agent: Agent) =>
                        aki(AgentsApi).agentsAgentsDestroy({
                            id: agent.pk,
                        })}
                >
                    <button slot="trigger" class="pf-c-button pf-m-plain">
                        <pf-tooltip
                            position="top"
                            content=${msg("Delete", { id: "agent.delete.tooltip" })}
                        >
                            <i aria-hidden="true" class="fas fa-trash"></i>
                        </pf-tooltip>
                    </button>
                </ak-forms-delete-bulk>`,
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-user-agent-list": UserAgentList;
    }
}
