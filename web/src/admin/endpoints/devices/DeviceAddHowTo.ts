import "#admin/endpoints/connectors/agent/AgentConnectorSetup";
import "#elements/Tabs";
import { aki } from "#common/api/client";

import { AKModal } from "#elements/dialogs/ak-modal";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { SlottedTemplateResult } from "#elements/types";

import { Connector, EndpointsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-endpoints-device-add")
export class DeviceAddHowTo extends AKModal {
    public override headline = msg("Connector setup");

    @state()
    protected connectors: Connector[] = [];

    public override connectedCallback(): void {
        super.connectedCallback();

        aki(EndpointsApi)
            .endpointsConnectorsList()
            .then((e) => {
                if (this.isConnected) {
                    this.connectors = e.results;
                }
            })
            .catch(showAPIErrorMessage);
    }

    protected renderSetup(connector: Connector): SlottedTemplateResult {
        switch (connector.component) {
            case "ak-endpoints-connector-agent-form":
                return html`<ak-endpoints-connector-agent-setup
                    .connector=${connector}
                ></ak-endpoints-connector-agent-setup>`;
        }

        return html`<p>${msg("Configured connector does not support setup.")}</p>`;
    }

    protected renderNone(): SlottedTemplateResult {
        return html`<p>
            ${msg(
                "No connectors configured. Navigate to connectors in the sidebar and create a connector.",
            )}
        </p>`;
    }

    protected override renderActions(): SlottedTemplateResult {
        return html`<footer
            aria-label=${msg("Form actions")}
            class="ak-c-dialog__footer"
            part="actions"
        >
            <button class="pf-c-button pf-m-primary" type="button" @click=${this.closeListener}>
                ${msg("Close")}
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
            ${
                this.connectors.length === 0
                    ? this.renderNone()
                    : html`<ak-tabs part="tabs" vertical>
                          ${this.connectors.map((c) => {
                              return html`<div
                                  role="tabpanel"
                                  tabindex="0"
                                  slot="page-${c.connectorUuid}"
                                  id="page-${c.connectorUuid}"
                                  aria-label="${c.verboseName} ${c.name}"
                                  class="pf-c-page__main-section pf-m-no-padding-mobile"
                              >
                                  ${this.renderSetup(c)}
                              </div>`;
                          })}
                      </ak-tabs>`
            }
        </div>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-device-add": DeviceAddHowTo;
    }
}
