import "#admin/users/ak-user-group-table";
import "#components/ak-status-label";
import "#elements/buttons/SpinnerButton/index";
import "#elements/forms/DeleteBulkForm";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { APIMessage, MessageLevel } from "#common/messages";
import { plural } from "#common/ui/locale/plurals";

import { modalInvoker, renderModal } from "#elements/dialogs";
import { Form } from "#elements/forms/Form";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { GroupForm } from "#admin/groups/ak-group-form";

import { CoreApi, Group, User } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, nothing, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-group-related-add")
export class RelatedGroupAdd extends Form<Group[]> {
    public override headline = msg("Add to existing group");
    public override submitLabel = msg("Add");

    @property({ attribute: false })
    public user?: User;

    protected override formatAPISuccessMessage(groups: Group[]): APIMessage {
        return {
            level: MessageLevel.success,
            message: plural(groups.length, {
                one: (formattedCount) =>
                    msg(str`Successfully added user to ${formattedCount} group.`, {
                        id: "groups.add-user.success.one",
                    }),
                other: (formattedCount) =>
                    msg(str`Successfully added user to ${formattedCount} groups.`, {
                        id: "groups.add-user.success.other",
                    }),
            }),
        };
    }

    protected override async send(groups: Group[]): Promise<Group[]> {
        await Promise.all(
            groups.map((group) =>
                aki(CoreApi).coreGroupsAddUserCreate({
                    groupUuid: group.pk,
                    userAccountRequest: {
                        pk: this.user?.pk || 0,
                    },
                }),
            ),
        );

        return groups;
    }
}

@customElement("ak-group-related-list")
export class RelatedGroupList extends Table<Group> {
    public static override verboseName = msg("Group", { id: "groups.verbose-name.label" });
    public static override verboseNamePlural = msg("Groups", {
        id: "groups.verbose-name-plural.label",
    });

    checkbox = true;
    clearOnRefresh = true;
    protected override searchEnabled = true;

    @property()
    order = "name";

    @property({ attribute: false })
    targetUser?: User;

    async apiEndpoint(): Promise<PaginatedResponse<Group>> {
        return aki(CoreApi).coreGroupsList({
            ...(await this.defaultEndpointConfig()),
            membersByPk: this.targetUser ? [this.targetUser.pk] : [],
            includeUsers: false,
        });
    }

    protected columns: TableColumn[] = [
        [msg("Name"), "name"],
        [msg("Superuser privileges?")],
        [msg("Actions"), null, msg("Row Actions")],
    ];

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            action="remove"
            action-subtext=${msg(
                str`Are you sure you want to remove user ${this.targetUser?.username} from the following groups?`,
            )}
            .objects=${this.selectedElements}
            .delete=${(item: Group) => {
                if (!this.targetUser) return;

                return aki(CoreApi).coreGroupsRemoveUserCreate({
                    groupUuid: item.pk,
                    userAccountRequest: {
                        pk: this.targetUser?.pk || 0,
                    },
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Remove")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    row(item: Group): SlottedTemplateResult[] {
        return [
            html`<a href=${toAdminInterface(`identity/groups/${item.pk}`)}>${item.name}</a>`,
            html`<ak-status-label type="neutral" ?good=${item.isSuperuser}></ak-status-label>`,
            html`<button
                class="pf-c-button pf-m-plain"
                ${modalInvoker(GroupForm, { instancePk: item.pk })}
            >
                <pf-tooltip position="top" content=${msg("Edit")}>
                    <i class="fas fa-edit" aria-hidden="true"></i>
                </pf-tooltip>
            </button>`,
        ];
    }

    protected openAddToGroupModal = () => {
        return renderModal(
            html`<ak-group-related-add .user=${this.targetUser}>
                <ak-user-group-table></ak-user-group-table>
            </ak-group-related-add>`,
        );
    };

    renderToolbar(): TemplateResult {
        return html`
            ${
                this.targetUser
                    ? html`<button
                          class="pf-c-button pf-m-primary"
                          @click=${this.openAddToGroupModal}
                      >
                          ${msg("Add to existing group")}
                      </button>`
                    : nothing
            }
            <button class="pf-c-button pf-m-secondary" ${modalInvoker(GroupForm)}>
                ${msg("Add new group")}
            </button>
            ${super.renderToolbar()}
        `;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-group-related-list": RelatedGroupList;
        "ak-group-related-add": RelatedGroupAdd;
    }
}
