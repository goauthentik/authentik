import "#components/ak-radio-input";
import "#components/ak-text-input";
import { aki } from "#common/api/client";

import { ModelForm } from "#elements/forms/ModelForm";
import { SlottedTemplateResult } from "#elements/types";

import { policyEngineModes } from "#admin/policies/PolicyEngineModes";

import {
    KerberosService,
    KerberosServiceRequest,
    PolicyEngineMode,
    ProvidersApi,
} from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

/**
 * The fields an admin edits. The provider isn't one of them: a new service belongs to the
 * provider whose page it's created from, and an existing service can't move.
 */
export type KerberosServiceFormData = Pick<
    KerberosServiceRequest,
    "name" | "principal" | "policyEngineMode"
>;

/**
 * Register or edit a service principal on a Kerberos provider.
 */
@customElement("ak-provider-kerberos-service-form")
export class KerberosServiceForm extends ModelForm<
    KerberosService,
    string,
    KerberosServiceFormData
> {
    public static override verboseName = msg("Kerberos Service", {
        id: "providers.kerberos.services.verbose-name",
    });

    public static override verboseNamePlural = msg("Kerberos Services", {
        id: "providers.kerberos.services.verbose-name-plural",
    });

    /**
     * The provider a new service is registered on.
     */
    @property({ type: Number, attribute: "provider-pk" })
    public providerPk: number | null = null;

    /**
     * The provider's realm, to show the principal clients will ask for.
     */
    @property({ type: String })
    public realm: string | null = null;

    #api = aki(ProvidersApi);

    protected override loadInstance(pbmUuid: string): Promise<KerberosService> {
        return this.#api.providersKerberosServicesRetrieve({ pbmUuid });
    }

    public override getSuccessMessage(): string {
        return this.instance
            ? msg("Successfully updated service.", {
                  id: "providers.kerberos.services.form.update.success",
              })
            : msg("Successfully registered service.", {
                  id: "providers.kerberos.services.form.create.success",
              });
    }

    public override send(data: KerberosServiceFormData): Promise<KerberosService> {
        const fields: KerberosServiceFormData = {
            name: data.name,
            principal: data.principal,
            policyEngineMode: data.policyEngineMode,
        };

        if (this.instance?.pk) {
            return this.#api.providersKerberosServicesPartialUpdate({
                pbmUuid: this.instance.pk,
                patchedKerberosServiceRequest: fields,
            });
        }

        if (this.providerPk === null) {
            return Promise.reject(new TypeError("A new service needs a provider"));
        }

        return this.#api.providersKerberosServicesCreate({
            kerberosServiceRequest: { ...fields, provider: this.providerPk },
        });
    }

    protected renderPrincipalHelp(): string {
        if (this.realm) {
            const example = `nfs/nfs.example.com@${this.realm}`;

            return msg(
                str`Two or three components separated by "/", without the realm, for example nfs/nfs.example.com. Clients ask for it with the realm added: ${example}.`,
                { id: "providers.kerberos.services.field.principal.description.realm" },
            );
        }

        return msg(
            'Two or three components separated by "/", without the realm, for example nfs/nfs.example.com.',
            { id: "providers.kerberos.services.field.principal.description" },
        );
    }

    protected override renderForm(): SlottedTemplateResult {
        return html`<ak-text-input
                name="name"
                label=${msg("Name", { id: "providers.kerberos.services.field.name.label" })}
                placeholder=${msg("Type a name for this service...", {
                    id: "providers.kerberos.services.field.name.placeholder",
                })}
                value=${ifDefined(this.instance?.name)}
                autocomplete="off"
                required
                ?autofocus=${!this.instance}
            ></ak-text-input>

            <ak-text-input
                name="principal"
                label=${msg("Service principal", {
                    id: "providers.kerberos.services.field.principal.label",
                })}
                placeholder="nfs/nfs.example.com"
                input-hint="code"
                value=${ifDefined(this.instance?.principal)}
                autocomplete="off"
                required
                help=${this.renderPrincipalHelp()}
            ></ak-text-input>

            <ak-radio-input
                label=${msg("Policy engine mode", {
                    id: "providers.kerberos.services.field.policy-engine-mode.label",
                })}
                name="policyEngineMode"
                required
                .value=${this.instance?.policyEngineMode ?? PolicyEngineMode.Any}
                .options=${policyEngineModes}
                help=${msg(
                    "How the policies, groups and users bound to this service are combined to decide who may get tickets for it.",
                    { id: "providers.kerberos.services.field.policy-engine-mode.description" },
                )}
            ></ak-radio-input>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-kerberos-service-form": KerberosServiceForm;
    }
}
