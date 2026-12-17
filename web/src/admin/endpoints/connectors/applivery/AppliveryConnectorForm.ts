import "#components/ak-secret-text-input";
import "#components/ak-switch-input";
import "#components/ak-text-input";
import "#elements/ak-dual-select/ak-dual-select-dynamic-selected-provider";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";
import { aki } from "#common/api/client";

import { ModelForm } from "#elements/forms/ModelForm";

import { certificateProvider, certificateSelector } from "#admin/brands/Certificates";

import { AppliveryConnector, AppliveryConnectorRequest, EndpointsApi } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-endpoints-connector-applivery-form")
export class AppliveryConnectorForm extends ModelForm<AppliveryConnector, string> {
    protected endpoints = {
        load: (connectorUuid: string) =>
            aki(EndpointsApi).endpointsAppliveryConnectorsRetrieve({
                connectorUuid,
            }),
        create: (data: AppliveryConnector) =>
            aki(EndpointsApi).endpointsAppliveryConnectorsCreate({
                appliveryConnectorRequest: data as unknown as AppliveryConnectorRequest,
            }),
        update: (connectorUuid: string, patchedAppliveryConnectorRequest: AppliveryConnector) =>
            aki(EndpointsApi).endpointsAppliveryConnectorsPartialUpdate({
                connectorUuid,
                patchedAppliveryConnectorRequest,
            }),
    };

    public override getSuccessMessage(): string {
        return this.instance
            ? msg("Successfully updated Applivery connector.", {
                  id: "endpoints.applivery.update.success",
              })
            : msg("Successfully created Applivery connector.", {
                  id: "endpoints.applivery.create.success",
              });
    }

    renderForm() {
        return html`<ak-text-input
                name="name"
                autofocus
                placeholder=${msg("Type a connector name...", {
                    id: "endpoints.applivery.name.placeholder",
                })}
                label=${msg("Connector name", {
                    id: "endpoints.applivery.name.label",
                })}
                value=${this.instance?.name ?? ""}
                required
            ></ak-text-input>
            <ak-switch-input
                name="enabled"
                label=${msg("Enabled", {
                    id: "endpoints.applivery.enabled.label",
                })}
                ?checked=${this.instance?.enabled ?? true}
            ></ak-switch-input>
            <ak-form-group
                label=${msg("Applivery settings", {
                    id: "endpoints.applivery.settings.label",
                })}
                open
            >
                <div class="pf-c-form">
                    <ak-text-input
                        name="url"
                        label=${msg("Applivery API URL", {
                            id: "endpoints.applivery.url.label",
                        })}
                        inputmode="url"
                        value=${this.instance?.url ?? "https://api.applivery.io/v1"}
                        required
                        input-hint="code"
                        help=${msg("Base URL of the Applivery API.", {
                            id: "endpoints.applivery.url.description",
                        })}
                    ></ak-text-input>
                    <ak-text-input
                        name="organizationId"
                        label=${msg("Organization ID", {
                            id: "endpoints.applivery.organization-id.label",
                        })}
                        value=${this.instance?.organizationId ?? ""}
                        required
                        input-hint="code"
                        help=${msg("Applivery Organization ID to synchronize devices from.", {
                            id: "endpoints.applivery.organization-id.description",
                        })}
                    ></ak-text-input>
                    <ak-secret-text-input
                        name="token"
                        label=${msg("Service Account token", {
                            id: "endpoints.applivery.token.label",
                        })}
                        placeholder=${msg("Provide your Applivery Service Account token...", {
                            id: "endpoints.applivery.token.placeholder",
                        })}
                        input-hint="code"
                        ?required=${!this.instance}
                        ?revealed=${!this.instance}
                        .help=${msg("Applivery Service Account bearer token.", {
                            id: "endpoints.applivery.token.description",
                        })}
                    ></ak-secret-text-input>
                    <ak-switch-input
                        name="mapUsers"
                        label=${msg("Map users", {
                            id: "endpoints.applivery.map-users.label",
                        })}
                        ?checked=${this.instance?.mapUsers ?? true}
                        help=${msg(
                            "When enabled, users assigned to devices in Applivery are mapped in authentik, granting them access to the device.",
                            { id: "endpoints.applivery.map-users.description" },
                        )}
                    ></ak-switch-input>
                    <ak-switch-input
                        name="mapSegmentsAccessGroup"
                        label=${msg("Map segments to device access group", {
                            id: "endpoints.applivery.map-segments.label",
                        })}
                        ?checked=${this.instance?.mapSegmentsAccessGroup ?? false}
                        help=${msg(
                            "When enabled, Applivery segments are mapped to device access groups. Missing device access groups are automatically created. Devices assigned to a different group are not re-assigned.",
                            { id: "endpoints.applivery.map-segments.description" },
                        )}
                    ></ak-switch-input>
                    <ak-switch-input
                        name="includeRawPayload"
                        label=${msg("Include raw platform payload", {
                            id: "endpoints.applivery.include-raw-payload.label",
                        })}
                        ?checked=${this.instance?.includeRawPayload ?? false}
                        help=${msg(
                            "Store Applivery's raw platform payload in device facts. Increases snapshot size significantly; enable only for debugging.",
                            { id: "endpoints.applivery.include-raw-payload.description" },
                        )}
                    ></ak-switch-input>
                    <ak-form-element-horizontal
                        label=${msg("Certificate authorities", {
                            id: "endpoints.applivery.certificate-authorities.label",
                        })}
                        name="certificateAuthorities"
                    >
                        <ak-dual-select-dynamic-selected
                            .provider=${certificateProvider}
                            .selector=${certificateSelector(this.instance?.certificateAuthorities)}
                            available-label=${msg("Available Certificates", {
                                id: "endpoints.applivery.certificate-authorities.available.label",
                            })}
                            selected-label=${msg("Selected Certificates", {
                                id: "endpoints.applivery.certificate-authorities.selected.label",
                            })}
                        ></ak-dual-select-dynamic-selected>
                        <p class="pf-c-form__helper-text">
                            ${msg(
                                "Certificate authorities which issue device certificates delivered by Applivery's SCEP Certificate Providers, used by the endpoint stage to validate certificates. If none are selected, the client certificates configured on the brand are used.",
                                { id: "endpoints.applivery.certificate-authorities.description" },
                            )}
                        </p>
                    </ak-form-element-horizontal>
                </div>
            </ak-form-group>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-connector-applivery-form": AppliveryConnectorForm;
    }
}
