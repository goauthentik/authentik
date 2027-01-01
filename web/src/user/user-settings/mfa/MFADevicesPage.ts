import "#elements/buttons/Dropdown";
import "#elements/buttons/ModalButton";
import "#elements/buttons/TokenCopyButton/index";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import "#user/user-settings/mfa/MFADeviceForm";
import "#elements/ak-tooltip";
import { aki } from "#common/api/client";
import { withNext } from "#common/api/config";
import { createPaginatedResponse } from "#common/api/responses";
import { deviceTypeName } from "#common/labels";
import { SentryIgnoredError } from "#common/sentry/error";

import { toUserInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, Table, TableColumn, Timestamp } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { AuthenticatorsApi, Device, UserSetting } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, nothing, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { guard } from "lit/directives/guard.js";
import { ifDefined } from "lit/directives/if-defined.js";

export const stageToAuthenticatorName = (stage: UserSetting) =>
    stage.title ?? `Invalid stage component ${stage.component}`;

@customElement("ak-user-settings-mfa")
export class MFADevicesPage extends Table<Device> {
    public static override verboseName = msg("Device", { id: "mfa-devices.verbose-name.label" });
    public static override verboseNamePlural = msg("Devices", {
        id: "mfa-devices.verbose-name-plural.label",
    });

    @property({ attribute: false })
    userSettings?: UserSetting[];

    public override checkbox = true;
    public override clearOnRefresh = true;

    public override label = msg("MFA Devices");
    public override makeItemKey = (i: Device) => `${i.type}/${i.pk}`;

    protected override emptyStateMessage = msg("No MFA devices enrolled.");

    async apiEndpoint(): Promise<PaginatedResponse<Device>> {
        const devices = await aki(AuthenticatorsApi).authenticatorsAllList();

        return createPaginatedResponse(devices);
    }

    protected columns: TableColumn[] = [
        [msg("Name")],
        [msg("Type")],
        [msg("Created at")],
        [msg("Last used at")],
        [msg("Actions"), null, msg("Row Actions")],
    ];

    protected renderEnrollButton(): SlottedTemplateResult {
        return guard([this.userSettings], () => {
            const settings = (this.userSettings || []).filter((stage) => {
                if (stage.component === "ak-user-settings-password") {
                    return false;
                }

                return stage.configureUrl;
            });

            if (settings.length === 0) {
                return nothing;
            }

            return html`<ak-dropdown class="pf-c-dropdown">
                <button
                    class="pf-m-primary pf-c-dropdown__toggle"
                    type="button"
                    id="add-mfa-toggle"
                    aria-haspopup="menu"
                    aria-controls="add-mfa-menu"
                    tabindex="0"
                >
                    <span class="pf-c-dropdown__toggle-text">${msg("Enroll")}</span>
                    <i class="fas fa-caret-down pf-c-dropdown__toggle-icon" aria-hidden="true"></i>
                </button>
                <menu
                    class="pf-c-dropdown__menu"
                    hidden
                    id="add-mfa-menu"
                    aria-labelledby="add-mfa-toggle"
                    tabindex="-1"
                >
                    ${settings.map((stage) => {
                        return html`<li role="presentation">
                            <a
                                role="menuitem"
                                href=${ifDefined(
                                    stage.configureUrl &&
                                        withNext(
                                            stage.configureUrl,
                                            toUserInterface("settings/credentials"),
                                        ),
                                )}
                                class="pf-c-dropdown__menu-item"
                            >
                                ${stageToAuthenticatorName(stage)}
                            </a>
                        </li>`;
                    })}
                </menu>
            </ak-dropdown>`;
        });
    }

    protected override renderToolbar(): TemplateResult {
        return html`${this.renderEnrollButton()} ${super.renderToolbar()}`;
    }

    async deleteWrapper(device: Device) {
        const api = aki(AuthenticatorsApi);
        const id = { id: parseInt(device.pk, 10) };

        switch (device.type) {
            case "authentik_stages_authenticator_duo.DuoDevice":
                return api.authenticatorsDuoDestroy(id);
            case "authentik_stages_authenticator_email.EmailDevice":
                return api.authenticatorsEmailDestroy(id);
            case "authentik_stages_authenticator_sms.SMSDevice":
                return api.authenticatorsSmsDestroy(id);
            case "authentik_stages_authenticator_totp.TOTPDevice":
                return api.authenticatorsTotpDestroy(id);
            case "authentik_stages_authenticator_static.StaticDevice":
                return api.authenticatorsStaticDestroy(id);
            case "authentik_stages_authenticator_webauthn.WebAuthnDevice":
                return api.authenticatorsWebauthnDestroy(id);
            default:
                throw new SentryIgnoredError(
                    msg(str`Device type ${device.verboseName} cannot be deleted`),
                );
        }
    }

    renderToolbarSelected(): TemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .delete=${(item: Device) => {
                return this.deleteWrapper(item);
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete")}
            </button>
        </ak-forms-delete-bulk>`;
    }

    row(item: Device): SlottedTemplateResult[] {
        const description = item.extraDescription
            ? html`<small>${item.extraDescription}</small>`
            : nothing;

        return [
            html`${item.name}`,
            html`<div>${deviceTypeName(item)}</div>
                ${
                    item.extraDescription && item.externalId
                        ? html`<ak-tooltip placement="top">
                              ${description}
                              <span slot="tooltip">${item.externalId}</span>
                          </ak-tooltip>`
                        : description
                } `,
            Timestamp(item.created),
            Timestamp(item.lastUsed),
            html`
                <ak-forms-modal>
                    <span slot="submit">${msg("Save Changes")}</span>
                    <span slot="header">${msg("Update Device")}</span>
                    <ak-user-mfa-form slot="form" deviceType=${item.type} .instancePk=${item.pk}>
                    </ak-user-mfa-form>
                    <span slot="trigger">
                        <ak-tooltip placement="top">
                            <button aria-label=${msg("Edit device")} class="pf-c-button pf-m-plain">
                                <i class="fas fa-edit" aria-hidden="true"></i>
                            </button>
                            <span slot="tooltip">${msg("Edit")}</span>
                        </ak-tooltip>
                    </span>
                </ak-forms-modal>
            `,
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-user-settings-mfa": MFADevicesPage;
    }
}
