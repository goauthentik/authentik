import "#components/ak-text-input";
import { aki } from "#common/api/client";

import { ModelForm } from "#elements/forms/ModelForm";

import { relatedOriginsField } from "#admin/stages/authenticator_webauthn/utils";

import { StagesApi, WebAuthnRPConfig } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-stage-authenticator-webauthn-rp-config-form")
export class WebAuthnRPConfigForm extends ModelForm<WebAuthnRPConfig, string> {
    public static override verboseName = msg("WebAuthn RP Config", {
        id: "webauthn-rp-config.verbose-name",
    });
    public static override verboseNamePlural = msg("WebAuthn RP Configs", {
        id: "webauthn-rp-config.verbose-name-plural",
    });

    #stagesAPI = aki(StagesApi);

    loadInstance(pk: string): Promise<WebAuthnRPConfig> {
        return this.#stagesAPI.stagesAuthenticatorWebauthnRpConfigsRetrieve({
            rpConfigUuid: pk,
        });
    }

    public override getSuccessMessage(): string {
        return this.instance
            ? msg("Successfully updated WebAuthn RP config.", {
                  id: "webauthn-rp-config.form.success.updated",
              })
            : msg("Successfully created WebAuthn RP config.", {
                  id: "webauthn-rp-config.form.success.created",
              });
    }

    protected override async send(data: WebAuthnRPConfig): Promise<WebAuthnRPConfig> {
        if (this.instance?.rpConfigUuid) {
            return this.#stagesAPI.stagesAuthenticatorWebauthnRpConfigsPartialUpdate({
                rpConfigUuid: this.instance.rpConfigUuid,
                patchedWebAuthnRPConfigRequest: data,
            });
        }

        return this.#stagesAPI.stagesAuthenticatorWebauthnRpConfigsCreate({
            webAuthnRPConfigRequest: data,
        });
    }

    protected override renderForm(): TemplateResult {
        return html`<ak-text-input
                required
                name="name"
                value="${this.instance?.name ?? ""}"
                label=${msg("Name", { id: "webauthn-rp-config.name.label" })}
                ?autofocus=${!this.instance}
            ></ak-text-input>

            <ak-text-input
                required
                name="rpId"
                input-hint="code"
                placeholder="example.com"
                value="${this.instance?.rpId ?? ""}"
                label=${msg("RP ID", { id: "webauthn-rp-config.rp-id.label" })}
                ?disabled=${!!this.instance}
                help=${
                    this.instance
                        ? msg(
                              "The RP ID cannot be changed, as all credentials registered for it would be invalidated.",
                              { id: "webauthn-rp-config.rp-id.description.immutable" },
                          )
                        : msg(
                              "The domain passkeys are bound to, for example example.com. Must not be a public suffix such as co.uk. Every brand using this config must have this domain or one of its subdomains as its domain, or have its origin listed as a related origin. Cannot be changed after creation.",
                              { id: "webauthn-rp-config.rp-id.description" },
                          )
                }
            ></ak-text-input>

            ${relatedOriginsField("origins", this.instance?.origins)}`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-stage-authenticator-webauthn-rp-config-form": WebAuthnRPConfigForm;
    }
}
