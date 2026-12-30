import "#elements/CodeEditor";
import "#elements/buttons/ActionButton/index";
import "#elements/ak-expand";
import { aki } from "#common/api/client";
import { downloadFile } from "#common/download";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { MessageLevel } from "#common/messages";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";

import {
    EndpointsAgentsConnectorsMdmConfigCreateRequest,
    EndpointsApi,
    MDMConfigResponse,
} from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-endpoints-agent-connector-config")
export class ConfigModal extends AKModal {
    //#region Properties

    public override headline = msg("Connector setup");

    @property({ attribute: false })
    public request?: EndpointsAgentsConnectorsMdmConfigCreateRequest;

    @state()
    protected config?: MDMConfigResponse;

    //#endregion

    //#region Event Listeners

    protected copyConfigListener = (): Promise<unknown> => {
        if (!navigator.clipboard) {
            return Promise.resolve(
                showMessage({
                    level: MessageLevel.info,
                    message: this.config?.config || "",
                }),
            );
        }

        return navigator.clipboard.writeText(this.config?.config || "");
    };

    protected downloadConfigListener = async (): Promise<void> => {
        if (!this.config) {
            return;
        }

        downloadFile({
            content: this.config.config,
            filename: this.config.filename,
            type: this.config.mimeType,
        });

        showMessage({
            level: MessageLevel.info,
            message: msg(str`Successfully downloaded ${this.config.filename}!`),
        });

        this.close();
    };

    //#endregion

    //#region Lifecycle

    protected override willUpdate(changedProperties: PropertyValues<this>): void {
        super.willUpdate(changedProperties);

        if (changedProperties.has("request") && this.request) {
            aki(EndpointsApi)
                .endpointsAgentsConnectorsMdmConfigCreate(this.request)
                .then((config) => {
                    if (this.isConnected) {
                        this.config = config;
                    }
                })
                .catch(async (error: unknown) => {
                    const parsedError = await parseAPIResponseError(error);

                    showMessage({
                        level: MessageLevel.error,
                        message: pluckErrorDetail(parsedError),
                    });
                });
        }
    }

    //#endregion

    //#region Render

    protected override renderActions(): SlottedTemplateResult {
        return html`<footer
            aria-label=${msg("Form actions")}
            class="ak-c-dialog__footer"
            part="actions"
        >
            <button class="pf-c-button pf-m-plain" type="button" @click=${this.closeListener}>
                ${msg("Close")}
            </button>
            <ak-action-button
                class="pf-m-secondary"
                ?disabled=${!this.config}
                .apiRequest=${this.copyConfigListener}
            >
                ${msg("Copy")}
            </ak-action-button>
            <ak-action-button
                class="pf-m-primary"
                ?disabled=${!this.config}
                .apiRequest=${this.downloadConfigListener}
            >
                ${msg("Download")}
            </ak-action-button>
        </footer>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<div
            class="ak-c-dialog__body ak-m-thin-scrollbar ak-m-scroll-shadows"
            part="body"
            role="region"
            aria-label=${msg("Dialog content")}
        >
            <ak-expand
                text-closed=${msg("Show MDM configuration")}
                text-open=${msg("Hide MDM configuration")}
            >
                <ak-code-editor
                    mode="xml"
                    readonly
                    value="${ifDefined(this.config?.config)}"
                ></ak-code-editor>
            </ak-expand>
        </div>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-agent-connector-config": ConfigModal;
    }
}
