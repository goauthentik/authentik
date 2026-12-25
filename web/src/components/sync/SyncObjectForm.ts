import "#elements/events/LogViewer";
import "#elements/forms/HorizontalFormElement";
import "#components/ak-switch-input";
import { PFSize } from "#common/enums";

import { Form } from "#elements/forms/Form";
import { SlottedTemplateResult } from "#elements/types";

import { AKSearchSelect } from "#components/ak-search-select-field";

import { groupSource, userSource } from "#admin/common/search-sources";

import {
    InitOverrideFunction,
    SyncObjectModelEnum,
    SyncObjectRequest,
    SyncObjectResult,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-sync-object-form")
export class SyncObjectForm extends Form<SyncObjectRequest> {
    //#region Properties

    public override size: PFSize = PFSize.Medium;
    public override submitLabel = msg("Sync");
    public override cancelButtonLabel = msg("Close");

    @property({ type: Number })
    public provider?: number;

    @property({ type: String, useDefault: true })
    public model: SyncObjectModelEnum = SyncObjectModelEnum.UnknownDefaultOpenApi;

    @state()
    protected result?: SyncObjectResult;

    @property({ attribute: false })
    public sync: (
        requestParameters: {
            id: number;
            syncObjectRequest: SyncObjectRequest;
        },
        initOverrides?: RequestInit | InitOverrideFunction,
    ) => Promise<SyncObjectResult> = (_, __) => {
        return Promise.reject();
    };

    //#endregion

    //#region Form Lifecycle

    public override getSuccessMessage(): string {
        return msg("Successfully triggered sync.");
    }

    protected override async send(data: SyncObjectRequest): Promise<void> {
        data.syncObjectModel = this.model;

        this.result = await this.sync({
            id: this.provider || 0,
            syncObjectRequest: data,
        });
    }

    //#endregion

    //#region Render

    protected renderSelectUser(): SlottedTemplateResult {
        return html`<ak-form-element-horizontal label=${msg("User")} name="syncObjectId">
            ${AKSearchSelect({
                name: "syncObjectId",
                source: userSource,
                placeholder: msg("Select a user..."),
                blankable: false,
            })}
        </ak-form-element-horizontal>`;
    }

    protected renderSelectGroup(): SlottedTemplateResult {
        return html`<ak-form-element-horizontal label=${msg("Group")} name="syncObjectId">
            ${AKSearchSelect({
                name: "syncObjectId",
                source: groupSource,
                placeholder: msg("Select a group..."),
                blankable: false,
            })}
        </ak-form-element-horizontal>`;
    }

    protected renderResult(): SlottedTemplateResult {
        return html`<ak-form-element-horizontal label=${msg("Log messages")}>
            <ak-log-viewer .items=${this.result?.messages}></ak-log-viewer>
        </ak-form-element-horizontal>`;
    }

    protected override renderForm(): SlottedTemplateResult {
        return html` ${
                this.model === SyncObjectModelEnum.AuthentikCoreModelsUser
                    ? this.renderSelectUser()
                    : nothing
            }
            ${
                this.model === SyncObjectModelEnum.AuthentikCoreModelsGroup
                    ? this.renderSelectGroup()
                    : nothing
            }
            <ak-switch-input
                name="overrideDryRun"
                label=${msg("Override dry-run mode")}
                help=${msg(
                    "When enabled, this sync will still execute mutating requests regardless of the dry-run mode in the provider.",
                )}
            ></ak-switch-input>
            ${this.result ? this.renderResult() : nothing}`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-sync-object-form": SyncObjectForm;
    }
}
