import "#admin/users/ak-user-group-table";
import "#components/ak-status-label";
import "#elements/buttons/SpinnerButton/index";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/HorizontalFormElement";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import { aki } from "#common/api/client";
import { APIMessage, MessageLevel } from "#common/messages";
import { plural } from "#common/ui/locale/plurals";

import { modalInvoker, TableSelectModal } from "#elements/dialogs";
import { Form } from "#elements/forms/Form";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { GroupForm } from "#admin/groups/ak-group-form";

import { CoreApi, Group, User } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, nothing, TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-group-related-add")
export class RelatedGroupAdd extends Form<{ groups: string[] }> {
    public static override verboseName = msg("Group");
    public static override submitVerb = msg("Add");
    public static override submittingVerb = msg("Adding");
    public static override createLabel = msg("Add");

    @property({ attribute: false })
    public user?: User;

    @state()
    public groupsToAdd: Group[] = [];

    protected override formatAPISuccessMessage(data: { groups: string[] }): APIMessage {
        const count = data.groups.length;

        return {
            level: MessageLevel.success,
            message: plural(count, {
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

    protected async send(data: { groups: string[] }): Promise<{ groups: string[] }> {
        await Promise.all(
            data.groups.map((group) => {
                return aki(CoreApi).coreGroupsAddUserCreate({
                    groupUuid: group,
                    userAccountRequest: {
                        pk: this.user?.pk || 0,
                    },
                });
            }),
        );

        return data;
    }

    #renderGroupTable = () => html`<ak-user-group-table></ak-user-group-table>`;

    #confirmGroups = (groups: Group[]) => {
        this.groupsToAdd = groups;
    };

    protected override renderForm(): TemplateResult {
        const selectModalProps = {
            headline: msg("Select Groups"),
            renderTable: this.#renderGroupTable,
            onConfirm: this.#confirmGroups,
        };

        return html`<ak-form-element-horizontal label=${msg("Groups to add")} name="groups">
            <div class="pf-c-input-group">
                <button
                    class="pf-c-button pf-m-control"
                    type="button"
                    aria-haspopup="dialog"
                    aria-label=${msg("Select groups", { id: "groups.select.aria-label" })}
                    ${modalInvoker(TableSelectModal, selectModalProps)}
                >
                    <pf-tooltip position="top" content=${msg("Add group")}>
                        <i class="fas fa-plus" aria-hidden="true"></i>
                    </pf-tooltip>
                </button>
                <div class="pf-c-form-control">
                    <ak-chip-group
                        ${modalInvoker(TableSelectModal, selectModalProps)}
                        placeholder=${msg("Select one or more groups...")}
                    >
                        ${this.groupsToAdd.map((group) => {
                            return html`<ak-chip
                                removable
                                value=${ifDefined(group.pk)}
                                @remove=${() => {
                                    const idx = this.groupsToAdd.indexOf(group);
                                    this.groupsToAdd.splice(idx, 1);
                                    this.requestUpdate();
                                }}
                            >
                                ${group.name}
                            </ak-chip>`;
                        })}
                    </ak-chip-group>
                </div>
            </div>
        </ak-form-element-horizontal>`;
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

    renderToolbar(): TemplateResult {
        return html`
            ${
                this.targetUser
                    ? html`<button
                          class="pf-c-button pf-m-primary"
                          ${modalInvoker(RelatedGroupAdd, { user: this.targetUser })}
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
