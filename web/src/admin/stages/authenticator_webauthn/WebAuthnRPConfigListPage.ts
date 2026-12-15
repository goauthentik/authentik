import "#admin/rbac/ObjectPermissionModal";
import "#admin/stages/authenticator_webauthn/WebAuthnRPConfigForm";
import "#elements/forms/DeleteBulkForm";
import "#elements/forms/ModalForm";
import { aki } from "#common/api/client";
import { truncateWords } from "#common/strings";

import { IconEditButton, ModalInvokerButton } from "#elements/dialogs";
import { PaginatedResponse, TableColumn } from "#elements/table/Table";
import { TablePage } from "#elements/table/TablePage";
import { SlottedTemplateResult } from "#elements/types";

import { WebAuthnRPConfigForm } from "#admin/stages/authenticator_webauthn/WebAuthnRPConfigForm";

import { ModelEnum, StagesApi, WebAuthnRPConfig } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-stage-authenticator-webauthn-rp-config-list")
export class WebAuthnRPConfigListPage extends TablePage<WebAuthnRPConfig> {
    public static override verboseName = msg("WebAuthn RP Config", {
        id: "webauthn-rp-config.verbose-name",
    });
    public static override verboseNamePlural = msg("WebAuthn RP Configs", {
        id: "webauthn-rp-config.verbose-name-plural",
    });

    protected override searchEnabled = true;
    public override searchPlaceholder = msg("Search by name or RP ID...", {
        id: "webauthn-rp-config.list.search.placeholder",
    });
    public pageTitle = msg("WebAuthn RP Configs", { id: "webauthn-rp-config.verbose-name-plural" });
    public pageDescription = msg(
        "Share passkeys and security keys across brands by giving them a fixed WebAuthn Relying Party ID.",
        { id: "webauthn-rp-config.list.description" },
    );
    public pageIcon = "pf-icon pf-icon-key";

    checkbox = true;
    clearOnRefresh = true;

    @property()
    order = "name";

    async apiEndpoint(): Promise<PaginatedResponse<WebAuthnRPConfig>> {
        return aki(StagesApi).stagesAuthenticatorWebauthnRpConfigsList(
            await this.defaultEndpointConfig(),
        );
    }

    // The table lowercases its verbose names, which would garble the acronyms
    public override formatEmptyStateMessage(): string {
        if (this.searchEnabled && this.search) {
            return msg(str`No WebAuthn RP config matches "${truncateWords(this.search, 50)}"`, {
                id: "webauthn-rp-config.list.empty-state.search",
            });
        }

        return msg("No WebAuthn RP configs found.", {
            id: "webauthn-rp-config.list.empty-state.default",
        });
    }

    protected override rowLabel(item: WebAuthnRPConfig): string | null {
        return item.name ?? null;
    }

    protected columns: TableColumn[] = [
        [msg("Name", { id: "webauthn-rp-config.name.label" }), "name"],
        [msg("RP ID", { id: "webauthn-rp-config.rp-id.label" }), "rp_id"],
        [msg("Related origins", { id: "webauthn-rp-config.related-origins.label" }), null],
        [
            msg("Actions", { id: "common.table.actions" }),
            null,
            msg("Row Actions", { id: "common.table.row-actions" }),
        ],
    ];

    protected override renderToolbarSelected(): SlottedTemplateResult {
        const disabled = this.selectedElements.length < 1;

        return html`<ak-forms-delete-bulk
            .objects=${this.selectedElements}
            .metadata=${(item: WebAuthnRPConfig) => {
                return [
                    {
                        key: msg("RP ID", { id: "webauthn-rp-config.rp-id.label" }),
                        value: item.rpId,
                    },
                ];
            }}
            .usedBy=${(item: WebAuthnRPConfig) => {
                return aki(StagesApi).stagesAuthenticatorWebauthnRpConfigsUsedByList({
                    rpConfigUuid: item.rpConfigUuid,
                });
            }}
            .delete=${(item: WebAuthnRPConfig) => {
                return aki(StagesApi).stagesAuthenticatorWebauthnRpConfigsDestroy({
                    rpConfigUuid: item.rpConfigUuid,
                });
            }}
        >
            <button ?disabled=${disabled} slot="trigger" class="pf-c-button pf-m-danger">
                ${msg("Delete", { id: "common.actions.delete" })}
            </button>
        </ak-forms-delete-bulk>`;
    }

    protected override row(item: WebAuthnRPConfig): SlottedTemplateResult[] {
        return [
            item.name,
            html`<code>${item.rpId}</code>`,
            item.origins?.length
                ? html`${item.origins.join(", ")}`
                : msg("-", { id: "webauthn-rp-config.list.related-origins.none" }),
            html`<div class="ak-c-table__actions">
                ${IconEditButton(WebAuthnRPConfigForm, item.rpConfigUuid, item.name)}

                <ak-rbac-object-permission-modal
                    model=${ModelEnum.AuthentikStagesAuthenticatorWebauthnWebauthnrpconfig}
                    objectPk=${item.rpConfigUuid}
                >
                </ak-rbac-object-permission-modal>
            </div>`,
        ];
    }

    protected override renderObjectCreate(): SlottedTemplateResult {
        return ModalInvokerButton(WebAuthnRPConfigForm);
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-stage-authenticator-webauthn-rp-config-list": WebAuthnRPConfigListPage;
    }
}
