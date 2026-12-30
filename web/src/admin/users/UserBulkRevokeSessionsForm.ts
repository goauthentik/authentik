import { aki } from "#common/api/client";
import { createPaginatedResponse } from "#common/api/responses";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { MessageLevel } from "#common/messages";
import { plural } from "#common/ui/locale/plurals";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showMessage } from "#elements/messages/MessageContainer";
import { StaticTable } from "#elements/table/StaticTable";
import { PaginatedResponse, TableColumn } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { CoreApi, User } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { css, CSSResult, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-user-bulk-revoke-sessions-table")
export class UserBulkRevokeSessionsTable extends StaticTable<User> {
    public static styles: CSSResult[] = [
        ...super.styles,
        css`
            .pf-c-table {
                tr > *:first-child {
                    --pf-c-table--cell--Width: 25%;
                    --pf-c-table--cell--MaxWidth: none;
                    --pf-c-table--cell--WhiteSpace: nowrap;
                    --pf-c-table--cell--Overflow: visible;
                    --pf-c-table--cell--TextOverflow: clip;
                }

                tr > *:nth-child(2) {
                    --pf-c-table--cell--WhiteSpace: normal;
                    --pf-c-table--cell--WordBreak: break-word;
                }

                tr > *:last-child {
                    --pf-c-table--cell--Width: 12rem;
                    --pf-c-table--cell--MinWidth: max-content;
                    --pf-c-table--cell--MaxWidth: none;
                    --pf-c-table--cell--WhiteSpace: nowrap;
                    --pf-c-table--cell--Overflow: visible;
                    --pf-c-table--cell--TextOverflow: clip;
                    text-align: end;
                }
            }
        `,
    ];

    //#region Properties

    @state()
    protected sessionCounts: Map<number, number> = new Map();

    protected override get columns(): TableColumn[] {
        return [[msg("Username")], [msg("Name")], [msg("Active Sessions")]];
    }

    //#endregion

    //#region Data

    protected override async apiEndpoint(): Promise<PaginatedResponse<User>> {
        const users = this.items ?? [];

        const entries = await Promise.all(
            users.map(async (user): Promise<[number, number]> => {
                try {
                    const sessions = await aki(CoreApi).coreAuthenticatedSessionsList({
                        userUsername: user.username,
                    });

                    return [user.pk, sessions.pagination.count];
                } catch {
                    return [user.pk, 0];
                }
            }),
        );

        if (this.isConnected) {
            this.sessionCounts = new Map(entries);
        }

        return createPaginatedResponse(this.items);
    }

    protected override rowLabel(item: User): string | null {
        return item.username || null;
    }

    //#endregion

    //#region Render

    protected override row(item: User): SlottedTemplateResult[] {
        const sessionCount = this.sessionCounts.get(item.pk);

        return [
            html`${item.username}`,
            html`${item.name || msg("No name set")}`,
            html`${
                sessionCount !== undefined
                    ? sessionCount
                    : html`<ak-spinner size="sm"></ak-spinner>`
            }`,
        ];
    }

    //#endregion
}

@customElement("ak-user-bulk-revoke-sessions")
export class UserBulkRevokeSessionsForm extends AKModal {
    //#region Properties

    public override headline = msg("Revoke Sessions");

    @property({ attribute: false })
    public users: User[] = [];

    @state()
    protected submitting = false;

    //#endregion

    //#region Event Listeners

    protected cancelListener = (): void => {
        this.close("close");
    };

    protected confirmListener = (): Promise<void> => {
        return this.confirm();
    };

    //#endregion

    //#region Actions

    public async confirm(): Promise<void> {
        if (this.submitting) {
            return;
        }

        let revokedCount = 0;

        this.submitting = true;

        try {
            // Get user IDs
            const userIds = this.users
                .map((user) => user.pk)
                .filter((pk): pk is number => pk !== undefined);

            // Delete all sessions for these users in a single API call
            if (userIds.length > 0) {
                const response = await aki(CoreApi).coreAuthenticatedSessionsBulkDeleteDestroy({
                    userPks: userIds,
                });

                revokedCount = response.deleted || 0;
            }

            this.onSuccess(revokedCount);
            this.close("submitted");
        } catch (error: unknown) {
            await this.onError(error);
        } finally {
            this.submitting = false;
        }
    }

    public onSuccess(revokedCount: number): void {
        const userCount = this.users.length;

        const users = plural(userCount, {
            one: (formattedCount) =>
                msg(str`${formattedCount} user`, { id: "users.revoke-sessions.user-count.one" }),
            other: (formattedCount) =>
                msg(str`${formattedCount} users`, { id: "users.revoke-sessions.user-count.other" }),
        });

        showMessage({
            message: plural(revokedCount, {
                one: (formattedCount) =>
                    msg(str`Successfully revoked ${formattedCount} session for ${users}.`, {
                        id: "users.revoke-sessions.success.one",
                        desc: "The second placeholder is a pluralized user count, such as '3 users'.",
                    }),
                other: (formattedCount) =>
                    msg(str`Successfully revoked ${formattedCount} sessions for ${users}.`, {
                        id: "users.revoke-sessions.success.other",
                        desc: "The second placeholder is a pluralized user count, such as '3 users'.",
                    }),
            }),
            level: MessageLevel.success,
        });
    }

    public async onError(error: unknown): Promise<void> {
        const parsedError = await parseAPIResponseError(error);

        showMessage({
            message: msg(str`Failed to revoke sessions: ${pluckErrorDetail(parsedError)}`),
            level: MessageLevel.error,
        });
    }

    //#endregion

    //#region Render

    protected override renderActions(): SlottedTemplateResult {
        return html`<footer
            aria-label=${msg("Form actions")}
            class="ak-c-dialog__footer"
            part="actions"
        >
            <button @click=${this.cancelListener} class="pf-c-button pf-m-plain" type="button">
                ${msg("Cancel")}
            </button>
            <button
                @click=${this.confirmListener}
                ?disabled=${this.submitting}
                class="pf-c-button pf-m-warning"
                type="button"
            >
                ${msg("Revoke Sessions")}
            </button>
        </footer>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<div
            class="ak-c-dialog__body ak-m-thin-scrollbar ak-m-scroll-shadows"
            part="body"
            role="region"
            aria-label=${msg("Dialog content")}
        >
            <div class="pf-c-form pf-m-horizontal">
                <p class="pf-c-title">
                    ${plural(this.users.length, {
                        one: (formattedCount) =>
                            msg(
                                str`Are you sure you want to revoke all sessions for ${formattedCount} user?`,
                                { id: "users.revoke-sessions.confirmation.one" },
                            ),
                        other: (formattedCount) =>
                            msg(
                                str`Are you sure you want to revoke all sessions for ${formattedCount} users?`,
                                { id: "users.revoke-sessions.confirmation.other" },
                            ),
                    })}
                </p>
                <p>
                    ${msg(
                        "This will force the selected users to re-authenticate on all their devices.",
                    )}
                </p>
            </div>
            <ak-user-bulk-revoke-sessions-table .items=${this.users}>
            </ak-user-bulk-revoke-sessions-table>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-user-bulk-revoke-sessions-table": UserBulkRevokeSessionsTable;
        "ak-user-bulk-revoke-sessions": UserBulkRevokeSessionsForm;
    }
}
