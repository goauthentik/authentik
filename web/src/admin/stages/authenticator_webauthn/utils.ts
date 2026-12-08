import "#components/ak-text-input";
import "#elements/ak-array-input";
import "#elements/forms/HorizontalFormElement";
import { DualSelectPair } from "#elements/ak-dual-select/types";

import { WebAuthnDeviceType } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";

/**
 * `ak-array-input` reads an edited row from the element that fires `change`, but the native
 * `<input>` inside `ak-text-input` fires it. Re-dispatch it from the `ak-text-input` instead.
 */
function forwardOriginChange(event: Event) {
    const host = event.currentTarget as HTMLElement;

    if (event.target === host) return;

    event.stopPropagation();
    host.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
}

export function additionalAcceptedOriginsField(name: string, origins: string[] = []) {
    return html`<ak-form-element-horizontal
        label=${msg("Additional accepted origins", { id: "webauthn.additional-origins.label" })}
        name=${name}
    >
        <ak-array-input
            .items=${origins}
            .newItem=${() => ""}
            .row=${(origin: string) => html`
                <ak-text-input
                    name="origin"
                    label=${msg("Origin", { id: "webauthn.additional-origins.entry.label" })}
                    .value=${origin}
                    @change=${forwardOriginChange}
                    input-hint="code"
                    required
                    style="width: 100%"
                ></ak-text-input>
            `}
        ></ak-array-input>
        <p class="pf-c-form__helper-text">
            ${msg(
                "Additional trusted origins, matched exactly, such as HTTPS or android:apk-key-hash origins. The current request origin is always accepted. Android apps also require externally hosted Digital Asset Links on the relying-party domain.",
                { id: "webauthn.additional-origins.description" },
            )}
        </p>
    </ak-form-element-horizontal>`;
}

export function relatedOriginsField(name: string, origins: string[] = []) {
    return html`<ak-form-element-horizontal
        label=${msg("Related origins", { id: "webauthn-rp-config.related-origins.label" })}
        name=${name}
    >
        <ak-array-input
            .items=${origins}
            .newItem=${() => ""}
            .row=${(origin: string) => html`
                <ak-text-input
                    name="origin"
                    label=${msg("Origin", { id: "webauthn-rp-config.related-origins.entry.label" })}
                    .value=${origin}
                    @change=${forwardOriginChange}
                    input-hint="code"
                    placeholder="https://login.example.net"
                    required
                    style="width: 100%"
                ></ak-text-input>
            `}
        ></ak-array-input>
        <p class="pf-c-form__helper-text">
            ${msg(
                "Origins outside the RP ID's domain that may use it, such as https://login.example.net. Browsers check them against https://<RP ID>/.well-known/webauthn, which authentik serves when the RP ID's domain is routed to it. Every listed origin can use passkeys for this RP ID, so only list origins you control.",
                { id: "webauthn-rp-config.related-origins.description" },
            )}
        </p>
    </ak-form-element-horizontal>`;
}

export function deviceTypeRestrictionPair(item: WebAuthnDeviceType): DualSelectPair {
    const label = item.description ? item.description : item.aaguid;

    return [
        item.aaguid,
        html`<div class="selection-main">${label}</div>
            <div class="selection-desc">${item.aaguid}</div>`,
        label,
    ];
}
