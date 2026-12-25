import "#admin/rbac/ObjectPermissionModal";
import "#elements/buttons/ActionButton/index";
import "#elements/buttons/SpinnerButton/index";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import "#components/tasks/TaskList";
import "#components/ak-status-label";
import "#elements/cards/SectionCard";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFSpacing from "@patternfly/patternfly/utilities/Spacing/spacing.css";

import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, TableColumn, Timestamp } from "#elements/table/Table";
import { TablePage } from "#elements/table/TablePage";
import { SlottedTemplateResult } from "#elements/types";

import renderDescriptionList, { DescriptionPair } from "#components/DescriptionList";

import { DataExport, ReportsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-data-export-list")
export class DataExportListPage extends TablePage<DataExport> {
    public static override verboseName = msg("Data export", {
        id: "data-exports.verbose-name.label",
    });
    public static override verboseNamePlural = msg("Data exports", {
        id: "data-exports.verbose-name-plural.label",
    });

    protected override searchEnabled = true;
    public pageTitle = msg("Data Exports");
    public pageDescription = msg("Manage past data exports.");
    public pageIcon = "pf-icon pf-icon-export";

    public override checkbox = true;
    public override clearOnRefresh = true;
    public override expandable = true;

    @property({ type: String })
    public order = "-requested_on";

    static styles = [...TablePage.styles, PFDescriptionList, PFSpacing];

    async apiEndpoint(): Promise<PaginatedResponse<DataExport>> {
        return aki(ReportsApi).reportsExportsList(await this.defaultEndpointConfig());
    }

    protected columns: TableColumn[] = [
        [msg("Data type"), "content_type__model"],
        [msg("Requested by"), "requested_by"],
        [msg("Creation date"), "requested_on"],
        [msg("Completed"), "completed"],
        [msg("Actions"), null, msg("Row actions")],
    ];

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .metadata=${(item: DataExport) => {
                return [
                    { key: msg("Data type"), value: item.contentType.verboseNamePlural },
                    { key: msg("Requested by"), value: item.requestedBy.username },
                    { key: msg("Creation date"), value: Timestamp(item.requestedOn) },
                ];
            }}
            .delete=${(item: DataExport) => {
                return aki(ReportsApi).reportsExportsDestroy({
                    id: item.id,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    row(item: DataExport): SlottedTemplateResult[] {
        return [
            html`${item.contentType.verboseNamePlural}`,
            html`<a href=${toAdminInterface(`identity/users/${item.requestedBy.pk}`)}
                >${item.requestedBy.username}</a
            >`,
            Timestamp(item.requestedOn),
            html`${
                item.completed
                    ? html`<ak-label status="success">${msg("Finished")}</ak-label>`
                    : html`<ak-label>${msg("Queued")}</ak-label>`
            }`,
            item.completed && item.fileUrl
                ? html`<div>
                      <a href="${item.fileUrl}">
                          <pf-tooltip position="top" content=${msg("Download")}>
                              <i class="fas fa-download" aria-hidden="true"></i>
                          </pf-tooltip>
                      </a>
                  </div>`
                : html``,
        ];
    }

    renderExpanded({ queryParams }: DataExport): TemplateResult {
        const queryParameterPairs: DescriptionPair[] = Object.entries(queryParams)
            .filter(([key, value]) => !(key === "page" || key === "pageSize") && value)
            .map(([key, value]) => [key, html`<pre>${value}</pre>`]);

        return html`<ak-section-card label=${msg("Query parameters")}>
            <div class="pf-u-mb-lg pf-u-mx-lg">
                ${renderDescriptionList(queryParameterPairs, { horizontal: true, compact: true })}
            </div>
        </ak-section-card>`;
    }

    protected renderEmpty(_inner?: TemplateResult): SlottedTemplateResult {
        return super.renderEmpty(
            html`<ak-empty-state icon=${this.pageIcon}
                ><span
                    >${msg(
                        html`To create a data export, navigate to
                            <a href=${toAdminInterface("identity/users")}>Directory > Users</a> or
                            to
                            <a href=${toAdminInterface("events/log")}
                                >Events and Monitoring > Logs</a
                            >.`,
                        { id: "data-exports.empty-state.description" },
                    )}</span
                >
            </ak-empty-state>`,
        );
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-data-export-list": DataExportListPage;
    }
}
