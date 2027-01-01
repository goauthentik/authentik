import "#admin/users/UserActiveForm";
import "#admin/users/UserForm";
import "#admin/users/UserImpersonateForm";
import "#admin/users/UserPasswordForm";
import "#admin/users/UserPasswordLockForm";
import "#components/ak-status-label";
import "#elements/forms/DeleteBulkForm";
import "#elements/ak-label";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFContent from "@patternfly/patternfly/components/Content/content.css";

import { aki } from "#common/api/client";
import { userTypeToLabel } from "#common/labels";
import { formatUserDisplayName, startAccountLockdown } from "#common/users";

import { AKElement } from "#elements/Base";
import { modalInvoker } from "#elements/dialogs";
import { ConfirmationForm } from "#elements/forms/ConfirmationForm";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { Timestamp } from "#elements/table/shared";
import { SlottedTemplateResult } from "#elements/types";

import { keyValueListStyles, renderKeyValueList } from "#components/KeyValueList";

import { RecoveryButtons } from "#admin/users/recovery";
import { ToggleUserActivationButton } from "#admin/users/UserActiveForm";
import { UserForm } from "#admin/users/UserForm";
import { UserImpersonateForm } from "#admin/users/UserImpersonateForm";
import Styles from "#admin/users/UserInfoCard.css";
import { UserOffboardingForm } from "#admin/users/UserOffboardingForm";
import { ToggleUserPasswordLockButton } from "#admin/users/UserPasswordLockForm";

import {
    CoreApi,
    LifecycleApi,
    OffboardingActionEnum,
    OffboardingStatusEnum,
    User,
    UserOffboarding,
    UserTypeEnum,
} from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { CSSResult, html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-user-info-card")
export class UserInfoCard extends AKElement {
    public static styles: CSSResult[] = [PFButton, PFCard, PFContent, keyValueListStyles, Styles];

    //#region Properties

    @property({ attribute: false })
    public user?: User;

    @property({ type: Number })
    public currentUserPk?: number;

    @property({ type: Boolean })
    public canImpersonate = false;

    @property({ type: Boolean })
    public hasEnterpriseLicense = false;

    @property({ type: Boolean })
    public brandHasRecoveryFlow = false;

    @state()
    protected pendingOffboarding: UserOffboarding | null = null;

    #api = aki(CoreApi);
    #lifecycleApi = aki(LifecycleApi);

    //#endregion

    //#region Event Listeners

    protected lockdownUser = async (): Promise<void> => {
        if (!this.user) {
            return;
        }

        return startAccountLockdown(this.user.pk).catch(showAPIErrorMessage);
    };

    protected deleteUser = async (user: User): Promise<unknown> => {
        return this.#api.coreUsersDestroy({ id: user.pk });
    };

    protected handleUserDeleted = (event: Event): void => {
        event.stopPropagation();
        window.history.back();
    };

    protected cancelOffboarding = async (): Promise<void> => {
        if (!this.pendingOffboarding) {
            return;
        }

        // ak-forms-confirm surfaces errors and refreshes the parent; we only
        // need to reload the local state so the button flips back to "Schedule".
        await this.#lifecycleApi.lifecycleUserOffboardingDestroy({
            id: this.pendingOffboarding.id,
        });

        await this.#loadOffboarding();
    };

    //#endregion

    //#region Lifecycle

    protected override updated(changed: PropertyValues<this>): void {
        super.updated(changed);

        if (changed.has("user") || changed.has("hasEnterpriseLicense")) {
            void this.#loadOffboarding();
        }
    }

    //#endregion

    //#region Data

    #loadOffboarding = async (): Promise<void> => {
        if (
            !this.user ||
            !this.hasEnterpriseLicense ||
            this.user.type === UserTypeEnum.InternalServiceAccount
        ) {
            this.pendingOffboarding = null;

            return;
        }

        try {
            const offboardings = await this.#lifecycleApi.lifecycleUserOffboardingList({
                userUuid: this.user.uuid,
                status: OffboardingStatusEnum.Pending,
            });

            if (this.isConnected) {
                this.pendingOffboarding = offboardings.results.at(0) ?? null;
            }
        } catch (error) {
            // Don't swallow: a transient failure must not flip the button to
            // "Schedule" and hide a real pending offboarding.
            showAPIErrorMessage(error);
        }
    };

    //#endregion

    //#region Render

    protected renderActionButtons(user: User): SlottedTemplateResult {
        const showImpersonate = this.canImpersonate && user.pk !== this.currentUserPk;

        const showEnterpriseActions =
            this.hasEnterpriseLicense &&
            user.pk !== this.currentUserPk &&
            user.type !== UserTypeEnum.InternalServiceAccount;

        const displayName = formatUserDisplayName(user);

        return html`<div class="ak-user-button-collection">
            <button
                class="pf-m-primary pf-c-button pf-m-block"
                type="button"
                ${UserForm.asInstanceInvoker(user.pk)}
            >
                ${msg("Edit User")}
            </button>

            ${ToggleUserActivationButton(user, { className: "pf-m-block" })}
            ${ToggleUserPasswordLockButton(user, {
                className: "pf-m-block",
                hasEnterpriseLicense: this.hasEnterpriseLicense,
            })}
            ${
                showEnterpriseActions
                    ? html`<button
                          class="pf-c-button pf-m-danger pf-m-block"
                          @click=${this.lockdownUser}
                          type="button"
                      >
                          ${msg("Account Lockdown")}
                      </button>`
                    : null
            }
            ${showEnterpriseActions ? this.renderOffboardingButton(user) : null}
            <ak-forms-delete-bulk
                verbose-name=${msg("User", { id: "users.verbose-name.label" })}
                verbose-name-plural=${msg("Users", { id: "users.verbose-name-plural.label" })}
                .objects=${[user]}
                .metadata=${(item: User) => [
                    { key: msg("Username"), value: item.username },
                    { key: msg("ID"), value: item.pk.toString() },
                    { key: msg("UID"), value: item.uid },
                ]}
                .usedBy=${(item: User) => this.#api.coreUsersUsedByList({ id: item.pk })}
                .delete=${this.deleteUser}
                @ak-refresh=${this.handleUserDeleted}
            >
                ${
                    user.pk === this.currentUserPk
                        ? html`<ak-label slot="notice" status="warning">
                              ${msg(
                                  str`Warning: You are about to delete user ${user.username}, but you are currently logged in as this user. Proceed at your own risk.`,
                                  { id: "users.delete.self-warning.description" },
                              )}
                          </ak-label>`
                        : null
                }
                <button slot="trigger" class="pf-c-button pf-m-danger pf-m-block" type="button">
                    ${msg("Delete")}
                </button>
            </ak-forms-delete-bulk>
            ${
                showImpersonate
                    ? html`<button
                          class="pf-c-button pf-m-tertiary pf-m-block"
                          type="button"
                          ${UserImpersonateForm.asInstanceInvoker(user.pk)}
                          aria-label=${msg(str`Impersonate ${displayName}`)}
                      >
                          <pf-tooltip
                              position="top"
                              content=${msg("Temporarily assume the identity of this user")}
                          >
                              <span>${msg("Impersonate")}</span>
                          </pf-tooltip>
                      </button>`
                    : null
            }
        </div> `;
    }

    protected renderOffboardingButton(user: User): SlottedTemplateResult {
        if (this.pendingOffboarding) {
            const offboarding = this.pendingOffboarding;

            const actionLabel =
                offboarding.action === OffboardingActionEnum.Delete
                    ? msg("Delete", { id: "offboarding.action.delete.label" })
                    : msg("Deactivate", { id: "offboarding.action.deactivate.label" });

            const yesNo = (value?: boolean) =>
                value
                    ? msg("Yes", { id: "common.boolean.yes" })
                    : msg("No", { id: "common.boolean.no" });

            // An offboarding an expiration rule scheduled is worded as an expiry, since
            // the administrator did not pick the date and the user's next login clears it.
            const ruleName = offboarding.rule ? offboarding.ruleObj?.name : null;

            const triggerLabel = ruleName
                ? msg("Cancel Expiration", { id: "user-expiration.cancel.trigger.label" })
                : msg("Cancel Offboarding", { id: "offboarding.cancel.trigger.label" });

            const triggerTooltip = ruleName
                ? msg(
                      str`Expires on ${offboarding.scheduledAt.toLocaleString()} due to inactivity (rule ${ruleName})`,
                      { id: "user-expiration.cancel.tooltip" },
                  )
                : msg(str`Offboarding scheduled for ${offboarding.scheduledAt.toLocaleString()}`, {
                      id: "offboarding.cancel.tooltip",
                  });

            const confirmHeadline = ruleName
                ? msg("Cancel scheduled expiration", {
                      id: "user-expiration.cancel.header",
                  })
                : msg("Cancel scheduled offboarding", {
                      id: "offboarding.cancel.header",
                  });

            const confirmBody = html`<p>
                    ${msg("The following scheduled offboarding will be cancelled:", {
                        id: "offboarding.cancel.description",
                    })}
                </p>
                <ul>
                    <li>
                        ${msg("Scheduled for", {
                            id: "offboarding.field.scheduled-for.label",
                        })}:
                        <strong>${offboarding.scheduledAt.toLocaleString()}</strong>
                    </li>
                    <li>
                        ${msg("Action", { id: "offboarding.field.action.label" })}:
                        <strong>${actionLabel}</strong>
                    </li>
                    <li>
                        ${msg("Revoke sessions", {
                            id: "offboarding.field.revoke-sessions.label",
                        })}:
                        <strong>${yesNo(offboarding.revokeSessions)}</strong>
                    </li>
                    <li>
                        ${msg("Revoke tokens", {
                            id: "offboarding.field.revoke-tokens.label",
                        })}:
                        <strong>${yesNo(offboarding.revokeTokens)}</strong>
                    </li>
                    ${
                        ruleName
                            ? html`<li>
                                  ${msg("Scheduled by", {
                                      id: "offboarding.column.scheduled-by",
                                  })}:
                                  <strong
                                      >${msg(str`expiration rule ${ruleName}`, {
                                          id: "user-expiration.cancel.scheduled-by",
                                      })}</strong
                                  >
                              </li>`
                            : null
                    }
                </ul>
                ${
                    ruleName
                        ? html`<p>
                              ${msg(
                                  "Canceling exempts this user from automatic expiration until their recorded last login advances. Application access and token refreshes do not end this exemption, even for Last activity rules. If they never log in again, they remain exempt.",
                                  { id: "user-expiration.cancel.exemption.description" },
                              )}
                          </p>`
                        : null
                }`;

            return html`<button
                class="pf-c-button pf-m-warning pf-m-block"
                type="button"
                aria-haspopup="dialog"
                ${modalInvoker(ConfirmationForm, {
                    headline: confirmHeadline,
                    body: confirmBody,
                    successMessage: msg("Successfully cancelled offboarding.", {
                        id: "offboarding.cancel.success",
                    }),
                    errorMessage: msg("Failed to cancel offboarding", {
                        id: "offboarding.cancel.error",
                    }),
                    action: msg("Cancel offboarding", { id: "offboarding.cancel.confirm.label" }),
                    actionLevel: "pf-m-warning",
                    onConfirm: this.cancelOffboarding,
                })}
            >
                <pf-tooltip position="top" content=${triggerTooltip}>
                    <span>${triggerLabel}</span>
                </pf-tooltip>
            </button>`;
        }

        return html`<button
            class="pf-c-button pf-m-warning pf-m-block"
            type="button"
            aria-haspopup="dialog"
            ${modalInvoker(UserOffboardingForm, {
                userId: user.pk,
                headline: msg("Schedule Offboarding", { id: "offboarding.schedule.header" }),
                submitLabel: msg("Schedule", { id: "offboarding.schedule.submit.label" }),
            })}
        >
            ${msg("Schedule Offboarding", { id: "offboarding.schedule.trigger.label" })}
        </button>`;
    }

    protected renderRecoveryButtons(user: User): SlottedTemplateResult {
        return html`<div class="ak-user-button-collection">
            ${RecoveryButtons({
                user,
                brandHasRecoveryFlow: this.brandHasRecoveryFlow,
                buttonClasses: "pf-m-block",
                emptyClasses: "ak-user-recovery-empty",
            })}
        </div>`;
    }

    protected renderEmpty(): SlottedTemplateResult {
        return html`<span class="ak-user-info-empty">-</span>`;
    }

    protected renderDate(value?: Date | null): SlottedTemplateResult {
        return value ? Timestamp(value) : this.renderEmpty();
    }

    protected override render(): SlottedTemplateResult {
        if (!this.user) {
            return null;
        }

        const user = this.user;

        return html`
            <div class="pf-c-card__title">${msg("User Info")}</div>
            <div class="pf-c-card__body ak-user-info-body">
                ${renderKeyValueList([
                    [msg("Username"), user.username],
                    [msg("Name"), user.name || this.renderEmpty()],
                    [msg("Email"), user.email || this.renderEmpty()],
                    [msg("Last login"), this.renderDate(user.lastLogin)],
                    [msg("Last password change"), this.renderDate(user.passwordChangeDate)],
                    [
                        msg("Active"),
                        html`<ak-status-label .good=${user.isActive}></ak-status-label>`,
                    ],
                    [msg("Type"), userTypeToLabel(user.type)],
                    [
                        msg("Superuser"),
                        html`<ak-status-label
                            type="neutral"
                            .good=${user.isSuperuser}
                        ></ak-status-label>`,
                    ],
                ])}
                <div class="ak-user-management ak-user-management-divider">
                    <section class="ak-user-management-section">
                        <h3 class="ak-user-management-heading">${msg("Actions")}</h3>
                        ${this.renderActionButtons(user)}
                    </section>
                    <section class="ak-user-management-section">
                        <h3 class="ak-user-management-heading">${msg("Recovery")}</h3>
                        ${this.renderRecoveryButtons(user)}
                    </section>
                </div>
            </div>
        `;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-user-info-card": UserInfoCard;
    }
}
