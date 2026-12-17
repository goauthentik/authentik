import "#components/ak-text-input";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";
import "#elements/utils/TimeDeltaHelp";
import { KerberosProvider, ValidationError } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { map } from "lit/directives/map.js";

/**
 * Encryption types the KDC uses for tickets and session keys. The server fixes these and
 * rejects any attempt to change them, so the form only shows them.
 */
export const KERBEROS_ENCTYPES = ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"];

export interface KerberosProviderFormProps {
    provider?: Partial<KerberosProvider> | null;
    errors?: ValidationError | null;
}

export function renderForm({ provider, errors }: KerberosProviderFormProps) {
    provider ||= {};
    errors ||= {};

    const editing = Boolean(provider.pk);
    const enctypes = provider.enctypes?.length ? provider.enctypes : KERBEROS_ENCTYPES;

    return html`
        <ak-text-input
            name="name"
            label=${msg("Provider Name", { id: "providers.kerberos.name.label" })}
            placeholder=${msg("Type a provider name...", {
                id: "providers.kerberos.name.placeholder",
            })}
            autocomplete="off"
            value=${ifDefined(provider.name)}
            .errorMessages=${errors.name}
            required
        >
        </ak-text-input>

        <ak-text-input
            name="realm"
            label=${msg("Realm", { id: "providers.kerberos.realm.label" })}
            placeholder="EXAMPLE.COM"
            input-hint="code"
            value=${ifDefined(provider.realm)}
            .errorMessages=${errors.realm}
            ?readonly=${editing}
            required
            help=${
                editing
                    ? msg(
                          "The realm can't be changed after the provider is created: the realm's principal database is tied to it.",
                          { id: "providers.kerberos.realm.description.readonly" },
                      )
                    : msg(
                          "Uppercase letters, digits, dots and hyphens, for example EXAMPLE.COM. The realm can't be changed after the provider is created.",
                          { id: "providers.kerberos.realm.description" },
                      )
            }
        >
        </ak-text-input>

        <ak-form-group
            open
            label=${msg("Ticket settings", { id: "providers.kerberos.tickets.label" })}
        >
            <div class="pf-c-form">
                <ak-text-input
                    name="maxTicketLifetime"
                    label=${msg("Maximum ticket lifetime", {
                        id: "providers.kerberos.max-ticket-lifetime.label",
                    })}
                    input-hint="code"
                    value=${provider.maxTicketLifetime ?? "hours=10"}
                    .errorMessages=${errors.maxTicketLifetime}
                    required
                    .bighelp=${html`<p class="pf-c-form__helper-text">
                            ${msg("The longest a ticket issued by the KDC is valid for.", {
                                id: "providers.kerberos.max-ticket-lifetime.description",
                            })}
                        </p>
                        <ak-utils-time-delta-help></ak-utils-time-delta-help>`}
                >
                </ak-text-input>
                <ak-text-input
                    name="maxRenewableLifetime"
                    label=${msg("Maximum renewable lifetime", {
                        id: "providers.kerberos.max-renewable-lifetime.label",
                    })}
                    input-hint="code"
                    value=${provider.maxRenewableLifetime ?? "days=7"}
                    .errorMessages=${errors.maxRenewableLifetime}
                    required
                    .bighelp=${html`<p class="pf-c-form__helper-text">
                            ${msg(
                                "The longest a ticket can be renewed for. Must be at least the maximum ticket lifetime.",
                                { id: "providers.kerberos.max-renewable-lifetime.description" },
                            )}
                        </p>
                        <ak-utils-time-delta-help></ak-utils-time-delta-help>`}
                >
                </ak-text-input>
                <ak-text-input
                    name="policyMaxAge"
                    label=${msg("Maximum decision age", {
                        id: "providers.kerberos.policy-max-age.label",
                    })}
                    input-hint="code"
                    value=${provider.policyMaxAge ?? "minutes=30"}
                    .errorMessages=${errors.policyMaxAge}
                    required
                    .bighelp=${html`<p class="pf-c-form__helper-text">
                            ${msg(
                                "authentik recomputes who may get tickets every few minutes and sends the decisions to the outpost. If the outpost's decisions are older than this, the KDC denies every ticket request until it gets fresh ones. Must be at least 10 minutes.",
                                { id: "providers.kerberos.policy-max-age.description" },
                            )}
                        </p>
                        <ak-utils-time-delta-help></ak-utils-time-delta-help>`}
                >
                </ak-text-input>
                <ak-form-element-horizontal
                    label=${msg("Encryption types", { id: "providers.kerberos.enctypes.label" })}
                >
                    <ul class="pf-c-list" data-test-id="kerberos-enctypes">
                        ${map(enctypes, (enctype) => html`<li><code>${enctype}</code></li>`)}
                    </ul>
                    <p class="pf-c-form__helper-text">
                        ${msg(
                            "Tickets and session keys use AES with SHA-2 (RFC 8009) only. These can't be changed.",
                            { id: "providers.kerberos.enctypes.description" },
                        )}
                    </p>
                </ak-form-element-horizontal>
            </div>
        </ak-form-group>
    `;
}
