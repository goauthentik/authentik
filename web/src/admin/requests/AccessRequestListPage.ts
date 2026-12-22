import "#components/ak-status-label";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFList from "@patternfly/patternfly/components/List/list.css";

import { aki } from "#common/api/client";
import { PaginatedResponse } from "#common/api/responses";
import { renderTargetSummary } from "#common/requests/utils";

import { modalInvoker } from "#elements/dialogs";
import { ConfirmationForm } from "#elements/forms/ConfirmationForm";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { RowType, Timestamp } from "#elements/table/Table";
import { TableColumn } from "#elements/table/TableColumn";
import { TablePage } from "#elements/table/TablePage";
import { SlottedTemplateResult } from "#elements/types";

import renderDescriptionList from "#components/DescriptionList";

import { AccessRequestFulfillForm } from "#admin/requests/AccessRequestFulfillForm";

import { GrantRequest, RequestsApi, RequestStatus } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement } from "lit/decorators.js";

function statusLabel(status: RequestStatus): string {
    switch (status) {
        case RequestStatus.Approved:
            return msg("Active");
        case RequestStatus.Denied:
            return msg("Denied");
        case RequestStatus.Revoked:
            return msg("Revoked");
        default:
            return msg("Pending");
    }
}

@customElement("ak-access-requests-list")
export class AccessRequestListPage extends TablePage<GrantRequest> {
    public pageTitle: string = msg("Access Requests");
    public pageDescription: string = "";
    public pageIcon: string = "";
    public expandable: boolean = true;
    public searchEnabled: boolean = true;

    static styles = [...super.styles, PFDescriptionList, PFList];

    protected async apiEndpoint(): Promise<PaginatedResponse<GrantRequest, object>> {
        return aki(RequestsApi).requestsGrantRequestsList({
            ...(await this.defaultEndpointConfig()),
        });
    }

    protected columns: TableColumn[] = [
        [msg("User"), "createdBy"],
        [msg("Created"), "created"],
        [msg("Apps")],
        [msg("Status"), "status"],
        [msg("Actions")],
    ];

    protected override renderExpanded(item: GrantRequest): SlottedTemplateResult {
        return html`${renderDescriptionList(
            [
                [
                    msg("Requester Data"),
                    html`<pre>${JSON.stringify(item.requesterData, null, 4)}</pre>`,
                ],
                [
                    msg("Targets"),
                    html`
                        <ul class="pf-c-list">
                            ${item.targetObjs.map((obj) => {
                                return html`<li>${obj.label} (${obj.verboseName})</li>`;
                            })}
                        </ul>
                    `,
                ],
            ],
            { horizontal: true },
        )}`;
    }

    protected renderActions(item: GrantRequest): SlottedTemplateResult {
        if (item.status === RequestStatus.Created) {
            return html`<button
                class="pf-c-button pf-m-secondary pf-m-block"
                type="button"
                aria-haspopup="dialog"
                ${modalInvoker(AccessRequestFulfillForm, {
                    request: item,
                })}
            >
                ${msg("Fulfill")}
            </button>`;
        }

        if (item.isActive) {
            return html`<button
                class="pf-c-button pf-m-danger"
                type="button"
                aria-haspopup="dialog"
                ${modalInvoker(ConfirmationForm, {
                    headline: msg("Revoke grant"),
                    body: html`<p>
                        ${msg(
                            "Are you sure you want to revoke this grant? Access will be removed immediately.",
                        )}
                    </p>`,
                    successMessage: msg("Successfully revoked grant"),
                    errorMessage: msg("Failed to revoke grant"),
                    action: msg("Revoke"),
                    onConfirm: () => {
                        return aki(RequestsApi).requestsGrantRequestsRevokeDestroy({
                            uuid: item.uuid || "",
                        });
                    },
                })}
            >
                ${msg("Revoke")}
            </button>`;
        }

        return nothing;
    }

    protected override row(item: GrantRequest): RowType[] {
        return [
            html`<a href=${toAdminInterface(`identity/users/${item.createdBy.pk}`)}>
                <div>${item.createdBy.username}</div>
                <small>${item.createdBy.name}</small>
            </a>`,
            Timestamp(item.created),
            renderTargetSummary(item.targetObjs),
            html`<ak-status-label
                .good=${item.isActive}
                good-label=${statusLabel(item.status)}
                bad-label=${statusLabel(item.status)}
                type="info"
            ></ak-status-label>`,
            this.renderActions(item),
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-access-requests-list": AccessRequestListPage;
    }
}
