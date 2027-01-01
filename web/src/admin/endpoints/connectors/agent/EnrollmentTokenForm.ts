import "#elements/forms/HorizontalFormElement";
import "#elements/forms/FormGroup";
import "#components/ak-text-input";
import "#components/ak-number-input";
import "#components/ak-switch-input";
import { aki } from "#common/api/client";
import { dateTimeLocal } from "#common/temporal";

import { ModelForm } from "#elements/forms/ModelForm";
import { WithBrandConfig } from "#elements/mixins/branding";
import { renderLabel } from "#elements/renderLabel";

import { AKSearchSelect } from "#components/ak-search-select-field";

import { deviceAccessGroupSource } from "#admin/common/search-sources";

import { EndpointsApi, EnrollmentToken, EnrollmentTokenRequest } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

const EXPIRATION_DURATION = 30 * 60 * 1000;

// 30 minutes

/**
 * Enrollment Token Form
 *
 * @property {string} instancePk - The primary key of the instance to load.
 */
@customElement("ak-endpoints-agent-enrollment-token-form")
export class EnrollmentTokenForm extends WithBrandConfig(ModelForm<EnrollmentToken, string>) {
    #api = aki(EndpointsApi);

    public static override verboseName = msg("Enrollment Token");
    public static override verboseNamePlural = msg("Enrollment Tokens");

    protected expirationMinimumDate = new Date();

    @state()
    protected expiresAt: Date | null = new Date(Date.now() + EXPIRATION_DURATION);

    @property({ type: String, attribute: "connector-id" })
    public connectorID: string | null = null;

    public override reset(): void {
        super.reset();

        this.expiresAt = new Date(Date.now() + EXPIRATION_DURATION);
    }

    async loadInstance(pk: string): Promise<EnrollmentToken> {
        const token = await aki(EndpointsApi).endpointsAgentsEnrollmentTokensRetrieve({
            tokenUuid: pk,
        });

        this.expiresAt = token.expiring
            ? new Date(token.expires || Date.now() + EXPIRATION_DURATION)
            : null;

        return token;
    }

    public override getSuccessMessage(): string {
        return this.instance
            ? msg("Successfully updated token.")
            : msg("Successfully created token.");
    }

    protected override async send(data: EnrollmentToken): Promise<EnrollmentToken> {
        if (!this.instance) {
            data.connector = this.connectorID || "";
        } else {
            data.connector = this.instance.connector;
        }

        if (this.instance) {
            return this.#api.endpointsAgentsEnrollmentTokensPartialUpdate({
                tokenUuid: this.instance.tokenUuid,
                patchedEnrollmentTokenRequest: data,
            });
        }

        return this.#api.endpointsAgentsEnrollmentTokensCreate({
            enrollmentTokenRequest: data as unknown as EnrollmentTokenRequest,
        });
    }

    //#region Event Listeners

    #expiringChangeListener = (event: Event) => {
        const expiringElement = event.target as HTMLInputElement;

        if (!expiringElement.checked) {
            this.expiresAt = null;

            return;
        }

        if (this.instance?.expiring && this.instance.expires) {
            this.expiresAt = new Date(this.instance.expires);

            return;
        }

        this.expiresAt = new Date(Date.now() + EXPIRATION_DURATION);
    };

    //#endregion

    //#region Rendering

    protected override renderForm() {
        return html`<ak-text-input
                name="name"
                placeholder=${msg("Type a name for the token...")}
                label=${msg("Token name")}
                value=${ifDefined(this.instance?.name)}
                required
                ?autofocus=${!this.instance}
            ></ak-text-input>
            <ak-form-element-horizontal label=${msg("Device Access Group")} name="deviceGroup">
                ${AKSearchSelect({
                    name: "deviceGroup",
                    source: deviceAccessGroupSource,
                    value: this.instance?.deviceGroup,
                    placeholder: msg("Select a device access group..."),
                })}
                <p class="pf-c-form__helper-text">
                    ${msg("Select a device access group to be added to upon enrollment.")}
                </p>
            </ak-form-element-horizontal>

            <ak-switch-input
                name="expiring"
                label=${msg("Expiring")}
                help=${msg(
                    "Whether the token will expire. Upon expiration, the token will be rotated.",
                )}
                @change=${this.#expiringChangeListener}
                ?checked=${this.expiresAt}
            ></ak-switch-input>

            <ak-form-element-horizontal name="expires">
                ${renderLabel(
                    {
                        slot: "label",
                        className: "pf-c-form__group-label",
                        htmlFor: "expiration-date-input",
                    },
                    msg("Expires on"),
                )}

                <input
                    id="expiration-date-input"
                    type="datetime-local"
                    value=${this.expiresAt ? dateTimeLocal(this.expiresAt) : ""}
                    min=${dateTimeLocal(this.expirationMinimumDate)}
                    ?disabled=${!this.expiresAt}
                    class="pf-c-form-control"
                />
            </ak-form-element-horizontal>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-endpoints-agent-enrollment-token-form": EnrollmentTokenForm;
    }
}
