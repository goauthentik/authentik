import "#admin/endpoints/connectors/agent/AgentConnectorViewPage";
import "#admin/endpoints/connectors/applivery/AppliveryConnectorViewPage";
import "#admin/endpoints/connectors/fleet/FleetConnectorViewPage";
import "#admin/endpoints/connectors/gdtc/GoogleChromeConnectorViewPage";
import "#admin/endpoints/connectors/microsoft_intune/MicrosoftIntuneConnectorViewPage";
import "#elements/EmptyState";
import "#elements/buttons/SpinnerButton/ak-spinner-button";
import PFPage from "@patternfly/patternfly/components/Page/page.css";

import { aki } from "#common/api/client";

import { AKElement } from "#elements/Base";
import { setPageDetails } from "#elements/router/meta";

import { Connector, EndpointsApi } from "@goauthentik/api";

import { CSSResult, html, PropertyValues, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-endpoints-connector-view")
export class ConnectorViewPage extends AKElement {
    @property({ type: String })
    set connectorID(value: string) {
        aki(EndpointsApi)
            .endpointsConnectorsRetrieve({
                connectorUuid: value,
            })
            .then((conn) => (this.connector = conn));
    }

    @property({ attribute: false })
    connector?: Connector;

    static styles: CSSResult[] = [PFPage];

    render(): TemplateResult {
        if (!this.connector) {
            return html`<ak-empty-state loading full-height></ak-empty-state>`;
        }

        switch (this.connector?.component) {
            case "ak-endpoints-connector-agent-form":
                return html`<ak-endpoints-connector-agent-view
                    connectorID=${ifDefined(this.connector.connectorUuid)}
                ></ak-endpoints-connector-agent-view>`;
            case "ak-endpoints-connector-applivery-form":
                return html`<ak-endpoints-connector-applivery-view
                    connectorID=${ifDefined(this.connector.connectorUuid)}
                ></ak-endpoints-connector-applivery-view>`;
            case "ak-endpoints-connector-fleet-form":
                return html`<ak-endpoints-connector-fleet-view
                    connectorID=${ifDefined(this.connector.connectorUuid)}
                ></ak-endpoints-connector-fleet-view>`;
            case "ak-endpoints-connector-gdtc-form":
                return html`<ak-endpoints-connector-google-chrome-view
                    connectorID=${ifDefined(this.connector.connectorUuid)}
                ></ak-endpoints-connector-google-chrome-view>`;
            case "ak-endpoints-connector-microsoft-intune-form":
                return html`<ak-endpoints-connector-microsoft-intune-view
                    connectorID=${ifDefined(this.connector.connectorUuid)}
                ></ak-endpoints-connector-microsoft-intune-view>`;
            default:
                return html`<p>Invalid connector type ${this.connector?.component}</p>`;
        }
    }

    updated(changed: PropertyValues<this>) {
        super.updated(changed);

        setPageDetails({
            icon: "pf-icon pf-icon-data-source",
            header: this.connector?.name,
            description: this.connector?.verboseName,
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-connector-view": ConnectorViewPage;
    }
}
