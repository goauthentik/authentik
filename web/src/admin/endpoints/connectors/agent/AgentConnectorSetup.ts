import "#elements/buttons/ActionButton/ak-action-button";
import "#elements/forms/SearchSelect/ak-search-select";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFGrid from "@patternfly/patternfly/layouts/Grid/grid.css";

import { aki } from "#common/api/client";
import { AKRefreshEvent } from "#common/events";

import { AKElement } from "#elements/Base";
import { listen } from "#elements/decorators/listen";
import { modalInvoker } from "#elements/dialogs";
import type { SearchSelect } from "#elements/forms/SearchSelect/ak-search-select";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";
import { SearchSelectSource, withQuery } from "#elements/forms/SearchSelect/shared";
import { SlottedTemplateResult } from "#elements/types";

import { ConfigModal } from "#admin/endpoints/connectors/agent/ConfigModal";

import {
    AgentConnector,
    DeviceFactsOSFamily,
    EndpointsApi,
    EnrollmentToken,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { css, CSSResult, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { createRef, ref } from "lit/directives/ref.js";

@customElement("ak-endpoints-connector-agent-setup")
export class AgentConnectorSetup extends AKElement {
    public static styles: CSSResult[] = [
        PFGrid,
        PFButton,
        PFList,
        css`
            .pf-l-grid__item.pf-m-12-col {
                padding: 1rem 0;
                display: flex;
                flex-direction: row;
                align-items: center;
                width: 100%;
            }
        `,
    ];

    //#region Properties

    @property({ attribute: false })
    public connector?: AgentConnector;

    @state()
    protected token?: EnrollmentToken;

    #tokenSelectRef = createRef<SearchSelect<EnrollmentToken>>();

    #tokenSource: SearchSelectSource<EnrollmentToken> = {
        fetchObjects: (query) =>
            aki(EndpointsApi)
                .endpointsAgentsEnrollmentTokensList(
                    withQuery(query, {
                        ordering: "name",
                        connector: this.connector?.connectorUuid,
                    }),
                )
                .then(({ results }) => results),
        keyOf: (token) => token.tokenUuid,
        labelOf: (token) => token.name,
        describe: (token) => html`${token.name}`,
    };

    //#endregion

    //#region Event Listeners

    @listen(AKRefreshEvent, { target: window })
    protected refreshListener(): void {
        this.#tokenSelectRef.value?.refresh();
    }

    protected tokenChangeListener = (event: SearchSelectChangeEvent<EnrollmentToken>): void => {
        this.token = event.detail.value ?? undefined;
    };

    //#endregion

    //#region Render

    protected override render(): SlottedTemplateResult {
        return html`<div class="pf-l-grid pf-m-gutter">
            <div class="pf-l-grid__item pf-m-6-col pf-l-grid">
                <div class="pf-l-grid__item pf-m-12-col">
                    <p>${msg("Download the latest package from here:")}</p>
                </div>
                <div class="pf-l-grid__item pf-m-12-col">
                    <p>${msg("Afterwards, select the enrollment token you want to use:")}</p>
                </div>
                <div class="pf-l-grid__item pf-m-12-col">
                    <p>
                        ${msg(
                            "Next, download the configuration to deploy the authentik Agent via MDM",
                        )}
                    </p>
                </div>
            </div>
            <div class="pf-l-grid__item pf-m-6-col pf-l-grid">
                <div class="pf-l-grid__item pf-m-12-col">
                    <ul class="pf-c-list pf-m-inline">
                        <li>
                            <a
                                class="pf-c-button pf-m-secondary"
                                target="_blank"
                                href="https://pkg.goauthentik.io/packages/authentik_windows-2025_agent/agent_local/agent.msi"
                                >${msg("Windows")}</a
                            >
                        </li>
                        <li>
                            <a
                                class="pf-c-button pf-m-secondary"
                                target="_blank"
                                href="https://pkg.goauthentik.io/packages/authentik_macos-15_agent/agent_local/authentik%20agent%20installer.pkg"
                                >${msg("macOS")}</a
                            >
                        </li>
                        <li>
                            <a
                                class="pf-c-button pf-m-secondary"
                                target="_blank"
                                href="https://pkg.goauthentik.io/"
                                >${msg("Linux")}</a
                            >
                        </li>
                    </ul>
                </div>
                <div class="pf-l-grid__item pf-m-12-col">
                    <ak-search-select
                        ${ref(this.#tokenSelectRef)}
                        .source=${this.#tokenSource}
                        placeholder=${msg("Select an enrollment token...")}
                        @ak-change=${this.tokenChangeListener}
                    ></ak-search-select>
                </div>
                <div class="pf-l-grid__item pf-m-12-col">
                    <ul class="pf-c-list pf-m-inline">
                        <li>
                            <button
                                type="button"
                                aria-haspopup="dialog"
                                class="pf-c-button pf-m-secondary"
                                ?disabled=${!this.token}
                                ${modalInvoker(ConfigModal, {
                                    request: {
                                        connectorUuid: this.connector?.connectorUuid || "",
                                        mDMConfigRequest: {
                                            platform: DeviceFactsOSFamily.Windows,
                                            enrollmentToken: this.token?.tokenUuid || "",
                                        },
                                    },
                                })}
                            >
                                ${msg("Windows")}
                            </button>
                        </li>
                        <li>
                            <button
                                type="button"
                                aria-haspopup="dialog"
                                class="pf-c-button pf-m-secondary"
                                ?disabled=${!this.token}
                                ${modalInvoker(ConfigModal, {
                                    request: {
                                        connectorUuid: this.connector?.connectorUuid || "",
                                        mDMConfigRequest: {
                                            platform: DeviceFactsOSFamily.MacOs,
                                            enrollmentToken: this.token?.tokenUuid || "",
                                        },
                                    },
                                })}
                            >
                                ${msg("macOS")}
                            </button>
                        </li>
                    </ul>
                </div>
            </div>
        </div> `;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-connector-agent-setup": AgentConnectorSetup;
    }
}
