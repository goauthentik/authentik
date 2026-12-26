import "#components/ak-text-input";
import "#components/ak-radio-input";
import "#components/ak-switch-input";
import "#elements/ak-dual-select/ak-dual-select-dynamic-selected-provider";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";
import "#elements/forms/ModalForm";
import "#elements/forms/Radio";
import "#elements/ak-toggle-group";
import "#elements/forms/SearchSelect/index";
import "#elements/utils/TimeDeltaHelp";
import "#admin/common/ak-crypto-keyring-manager-form";
import { propertyMappingsProvider, propertyMappingsSelector } from "./SAMLProviderFormHelpers.js";
import {
    availableHashes,
    DEFAULT_HASH_ALGORITHM,
    digestAlgorithmOptions,
    encryptionAlgorithmOptions,
    logoutMethodOptions,
    retrieveSignatureAlgorithm,
} from "./SAMLProviderOptions.js";

import { PFSize } from "#common/enums";

import { RadioOption } from "#elements/forms/Radio";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";

import { AKCertificateSearch } from "#admin/common/AKCertificateSearch";
import { XMLSigningKeyTypes } from "#admin/common/certificate-key-types";
import {
    AKAuthenticationFlowField,
    AKAuthorizationFlowField,
    AKInvalidationFlowField,
} from "#admin/providers/components/flow-fields";
import {
    AKAuthnContextClassRefMappingField,
    AKNameIDMappingField,
} from "#admin/providers/components/saml-property-mapping-fields";
import {
    oauth2ProvidersProvider,
    oauth2ProvidersSelector,
} from "#admin/providers/oauth2/OAuth2ProvidersProvider";

import {
    KeyTypeEnum,
    SAMLBindingsEnum,
    SAMLNameIDPolicyEnum,
    SAMLProvider,
    ValidationError,
    CertificateKeyPair,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing, TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { keyed } from "lit/directives/keyed.js";

const serviceProviderBindingOptions: RadioOption<SAMLBindingsEnum>[] = [
    {
        label: msg("Redirect"),
        value: SAMLBindingsEnum.Redirect,
    },
    {
        label: msg("Post"),
        value: SAMLBindingsEnum.Post,
    },
];

type KeyMode = "kp" | "ring";

const keyModeOptions: RadioOption<KeyMode>[] = [
    { label: msg("Single keypair"), value: "kp", default: true },
    { label: msg("Key ring"), value: "ring" },
];

function renderHasSigningKp(provider: Partial<SAMLProvider>) {
    return html` <ak-switch-input
            name="signAssertion"
            label=${msg("Sign assertions")}
            ?checked=${provider.signAssertion ?? true}
            help=${msg("When enabled, the assertion element of the SAML response will be signed.")}
        >
        </ak-switch-input>

        <ak-switch-input
            name="signResponse"
            label=${msg("Sign responses")}
            ?checked=${provider.signResponse ?? false}
            help=${msg("When enabled, the SAML response will be signed.")}
        >
        </ak-switch-input>
        <ak-switch-input
            name="signLogoutRequest"
            label=${msg("Sign logout requests")}
            ?checked=${provider?.signLogoutRequest ?? false}
            help=${msg("When enabled, SAML logout requests will be signed.")}
        >
        </ak-switch-input>
        <ak-switch-input
            name="signLogoutResponse"
            label=${msg("Sign logout response")}
            ?checked=${provider?.signLogoutResponse ?? false}
            help=${msg("When enabled, SAML logout responses will be signed.")}
        >
        </ak-switch-input>`;
}

function renderHasSlsUrl(
    provider: Partial<SAMLProvider>,
    hasPostBinding: boolean = false,
    setSlsBinding: (ev: Event) => void,
    logoutMethod: string,
    setLogoutMethod?: (ev: Event) => void,
) {
    return html`<ak-radio-input
            label=${msg("SLS Binding")}
            name="slsBinding"
            .options=${serviceProviderBindingOptions}
            .value=${provider?.slsBinding ?? SAMLBindingsEnum.Redirect}
            help=${msg(
                "Determines how authentik sends the logout response back to the Service Provider.",
            )}
            @change=${setSlsBinding}
        >
        </ak-radio-input>
        <ak-radio-input
            label=${msg("Logout Method")}
            name="logoutMethod"
            .options=${logoutMethodOptions(hasPostBinding)}
            .value=${logoutMethod}
            help=${msg("Method to use for logout when SLS URL is configured.")}
            @change=${setLogoutMethod}
        >
        </ak-radio-input>`;
}

export interface SAMLProviderFormProps {
    provider?: Partial<SAMLProvider> | null;
    errors?: ValidationError | null;
    setHasSigningKp: (event: SearchSelectChangeEvent<CertificateKeyPair>) => void;
    hasSigningKp: boolean;
    signingKeyType: KeyTypeEnum | null;
    setHasEncryptionKp: (event: SearchSelectChangeEvent<CertificateKeyPair>) => void;
    hasEncryptionKp: boolean;
    setHasSlsUrl: (ev: Event) => void;
    hasSlsUrl: boolean;
    setSlsBinding: (ev: Event) => void;
    hasPostBinding: boolean;
    logoutMethod: string;
    setLogoutMethod?: (ev: Event) => void;
    signingKeyMode?: "kp" | "ring";
    setSigningKeyMode?: (ev: Event) => void;
    verificationKeyMode?: "kp" | "ring";
    setVerificationKeyMode?: (ev: Event) => void;
    encryptionKeyMode?: "kp" | "ring";
    setEncryptionKeyMode?: (ev: Event) => void;
    /** Bumped to re-create the key mode radios, so they go back to the current mode. */
    keyModeRevision?: number;
    configurationMode?: "manual" | "metadata" | "file";
    setConfigurationMode?: (ev: Event) => void;
    /** Modes offered in the toggle. The application wizard has no way to submit a file. */
    allowedModes?: ("manual" | "metadata" | "file")[];
}

function renderKeyRingFixed(
    fieldName: "verificationKpRing" | "encryptionKpRing" | "signingKpRing",
    currentRingUuid: string | undefined | null,
    label: string,
): TemplateResult {
    const hasRing = !!currentRingUuid;

    return html`
        <ak-form-element-horizontal label=${label}>
            <div class="pf-c-input-group" style="width: 100%;">
                ${
                    hasRing
                        ? html`
                              <ak-forms-modal size=${PFSize.XLarge}>
                                  <span slot="header">${msg("Manage key ring")}</span>
                                  <span slot="submit">${msg("Save")}</span>

                                  <ak-crypto-keyring-manager-form
                                      slot="form"
                                      ring-uuid=${currentRingUuid!}
                                      ?require-key=${fieldName === "signingKpRing"}
                                      .allowedKeyTypes=${XMLSigningKeyTypes}
                                  ></ak-crypto-keyring-manager-form>

                                  <button
                                      slot="trigger"
                                      class="pf-c-button pf-m-secondary"
                                      type="button"
                                  >
                                      ${msg("Manage")}
                                  </button>
                              </ak-forms-modal>
                          `
                        : html`
                              <button class="pf-c-button pf-m-secondary" type="button" disabled>
                                  ${msg("Not created")}
                              </button>
                          `
                }
            </div>

            <p class="pf-c-form__helper-text">
                ${
                    hasRing
                        ? msg("This ring is bound to this provider.")
                        : msg("No ring is attached yet. Apply metadata to create.")
                }
            </p>
        </ak-form-element-horizontal>
    `;
}

export function renderForm({
    provider,
    errors,
    setHasSigningKp,
    hasSigningKp,
    signingKeyType,
    setHasEncryptionKp,
    hasEncryptionKp,
    setHasSlsUrl,
    hasSlsUrl,
    setSlsBinding,
    hasPostBinding,
    logoutMethod,
    setLogoutMethod,
    signingKeyMode,
    setSigningKeyMode,
    verificationKeyMode,
    setVerificationKeyMode,
    encryptionKeyMode,
    setEncryptionKeyMode,
    keyModeRevision,
    configurationMode,
    setConfigurationMode,
    allowedModes = ["manual", "metadata", "file"],
}: SAMLProviderFormProps) {
    provider ||= {};
    errors ||= {};
    const isMetadata = configurationMode === "metadata";
    const isFile = configurationMode === "file";
    // ACS URL and audience come from the metadata in both metadata modes
    const fromMetadata = isMetadata || isFile;

    // Says which settings the chosen block takes, so the block is clear at a glance.
    const paneHelp = isMetadata
        ? msg("The settings are read from the metadata URL and updated periodically.")
        : isFile
          ? msg("The settings are read from the selected metadata file once, when you save.")
          : msg("The settings below are entered by hand.");

    // Get available hash algorithms for the selected key type
    const keyType = signingKeyType ?? KeyTypeEnum.Rsa;

    return html` <ak-text-input
            name="name"
            value=${ifDefined(provider.name)}
            label=${msg("Name")}
            required
            .errorMessages=${errors.name}
        ></ak-text-input>
        ${AKAuthorizationFlowField({
            value: provider.authorizationFlow,
            errors: errors.authorizationFlow,
        })}

        <ak-form-group open label="${msg("Protocol settings")}">
            <div class="pf-c-form">
                <div class="pf-c-card pf-m-selectable pf-m-selected">
                    <div class="pf-c-card__body">
                        <ak-toggle-group
                            value=${configurationMode ?? "manual"}
                            @ak-toggle=${setConfigurationMode}
                        >
                            ${allowedModes.includes("manual") ? html`<option value="manual">${msg("Manual configuration")}</option>` : nothing}
                            ${allowedModes.includes("metadata") ? html`<option value="metadata">${msg("Metadata URL")}</option>` : nothing}
                            ${allowedModes.includes("file") ? html`<option value="file">${msg("Metadata file")}</option>` : nothing}
                        </ak-toggle-group>
                    </div>
                    <div class="pf-c-card__footer">
                        <div class="pf-c-form">
                            <p class="pf-c-form__helper-text">${paneHelp}</p>

                            ${
                                isMetadata
                                    ? html`
                                          <ak-text-input
                                              name="metadataUrl"
                                              label=${msg("Metadata URL")}
                                              placeholder=${msg("https://...")}
                                              input-hint="code"
                                              inputmode="url"
                                              value="${ifDefined(provider.metadataUrl)}"
                                              required
                                              .errorMessages=${errors.metadataUrl}
                                              help=${msg(
                                                  "URL of the Service Provider's metadata. The ACS URL, audience, bindings and certificates are updated from it periodically.",
                                              )}
                                          ></ak-text-input>
                                          <ak-switch-input
                                              name="metadataPeriodicUpdate"
                                              label=${msg("Update from metadata periodically")}
                                              ?checked=${provider.metadataPeriodicUpdate ?? true}
                                              help=${msg(
                                                  "When turned off, the metadata URL is not checked again. The current settings stay as they are.",
                                              )}
                                          ></ak-switch-input>
                                          <ak-form-element-horizontal
                                              label=${msg("Trust certificate")}
                                              name="metadataTrustKp"
                                          >
                                              ${AKCertificateSearch({ name: "metadataTrustKp", value: provider.metadataTrustKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes })}
                                              <p class="pf-c-form__helper-text">
                                                  ${msg("Optional. When set, the metadata must be signed by this certificate.")}
                                              </p>
                                          </ak-form-element-horizontal>
                                          <ak-switch-input
                                              name="metadataAcceptPublishedCerts"
                                              label=${msg("Accept certificates in the metadata")}
                                              ?checked=${provider.metadataAcceptPublishedCerts ?? true}
                                              help=${msg(
                                                  "If no trust certificate is set, check the signature against the certificates in the metadata itself. When turned off, the metadata is accepted only with a trust certificate.",
                                              )}
                                          ></ak-switch-input>
                                      `
                                    : isFile
                                      ? html`
                                            <ak-form-element-horizontal
                                                label=${msg("Metadata file")}
                                                name="metadataFile"
                                            >
                                                <input
                                                    type="file"
                                                    class="pf-c-form-control"
                                                    accept=".xml"
                                                    required
                                                />
                                                <p class="pf-c-form__helper-text">
                                                    ${msg("The selected XML file is applied once when you save. It is not updated periodically.")}
                                                </p>
                                            </ak-form-element-horizontal>
                                            <ak-form-element-horizontal
                                                label=${msg("Trust certificate")}
                                                name="metadataTrustKp"
                                            >
                                                ${AKCertificateSearch({ name: "metadataTrustKp", value: provider.metadataTrustKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes })}
                                                <p class="pf-c-form__helper-text">
                                                    ${msg("Optional. When set, the metadata must be signed by this certificate.")}
                                                </p>
                                            </ak-form-element-horizontal>
                                            <ak-switch-input
                                                name="metadataAcceptPublishedCerts"
                                                label=${msg("Accept certificates in the metadata")}
                                                ?checked=${provider.metadataAcceptPublishedCerts ?? true}
                                                help=${msg(
                                                    "If no trust certificate is set, check the signature against the certificates in the metadata itself. When turned off, the metadata is accepted only with a trust certificate.",
                                                )}
                                            ></ak-switch-input>
                                        `
                                      : nothing
                            }
                        </div>
                    </div>
                </div>

                <ak-text-input
                    name="acsUrl"
                    label=${msg("ACS URL")}
                    placeholder=${msg("https://...")}
                    input-hint="code"
                    inputmode="url"
                    value="${ifDefined(provider.acsUrl)}"
                    required
                    ?readonly=${fromMetadata}
                    .errorMessages=${errors.acsUrl}
                    help=${fromMetadata ? msg("Filled in from the metadata.") : ""}
                ></ak-text-input>
                <ak-text-input
                    name="audience"
                    label=${msg("Audience")}
                    placeholder="https://..."
                    input-hint="code"
                    inputmode="url"
                    value="${ifDefined(provider.audience)}"
                    ?readonly=${fromMetadata}
                    .errorMessages=${errors.audience}
                    help=${fromMetadata ? msg("Filled in from the metadata.") : ""}
                ></ak-text-input>
                <ak-text-input
                    name="slsUrl"
                    label=${msg("SLS URL")}
                    placeholder=${msg("https://...")}
                    input-hint="code"
                    inputmode="url"
                    value="${ifDefined(provider.slsUrl)}"
                    .errorMessages=${errors.slsUrl}
                    help=${msg(
                        "Optional Single Logout Service URL to send logout responses to. If not set, no logout response will be sent.",
                    )}
                    @input=${setHasSlsUrl}
                ></ak-text-input>
                ${
                    hasSlsUrl
                        ? renderHasSlsUrl(
                              provider,
                              hasPostBinding,
                              setSlsBinding,
                              logoutMethod,
                              setLogoutMethod,
                          )
                        : nothing
                }
            </div>
        </ak-form-group>

        <ak-form-group label="${msg("Advanced flow settings")}">
            <div class="pf-c-form">
                ${AKAuthenticationFlowField({ value: provider.authenticationFlow })}
                ${AKInvalidationFlowField({ value: provider.invalidationFlow })}
            </div>
        </ak-form-group>

        <ak-form-group label="${msg("Advanced protocol settings")}">
            <div class="pf-c-form">
                <!-- Signing -->
                ${keyed(
                    keyModeRevision ?? 0,
                    html`<ak-radio-input
                        label=${msg("Signing key source")}
                        name="signingKeyMode"
                        .options=${keyModeOptions}
                        .value=${signingKeyMode}
                        help=${msg("Choose a single keypair or a key ring for signing.")}
                        @change=${setSigningKeyMode}
                    >
                    </ak-radio-input>`,
                )}
                ${
                    signingKeyMode === "kp"
                        ? html`
                              <ak-form-element-horizontal
                                  label=${msg("Signing Certificate")}
                                  name="signingKp"
                              >
                                  ${AKCertificateSearch({ name: "signingKp", value: provider.signingKp, singleton: true, allowedKeyTypes: XMLSigningKeyTypes, onChange: setHasSigningKp })}
                                  <p class="pf-c-form__helper-text">
                                      ${msg(
                                          "Certificate used to sign outgoing Responses going to the Service Provider.",
                                      )}
                                  </p>
                              </ak-form-element-horizontal>
                              ${hasSigningKp ? renderHasSigningKp(provider) : nothing}
                          `
                        : html`
                              ${renderKeyRingFixed(
                                  "signingKpRing",
                                  provider.signingKpRing,
                                  msg("Signing Key ring"),
                              )}
                              ${renderHasSigningKp(provider)}
                          `
                }

                <!-- Verification -->
                ${keyed(
                    keyModeRevision ?? 0,
                    html`<ak-radio-input
                        label=${msg("Verification key source")}
                        name="verificationKeyMode"
                        .options=${keyModeOptions}
                        .value=${verificationKeyMode}
                        help=${msg(
                            "Choose a single certificate or a key ring for request/response verification.",
                        )}
                        @change=${setVerificationKeyMode}
                    >
                    </ak-radio-input>`,
                )}
                ${
                    verificationKeyMode === "kp"
                        ? html`
                              <ak-form-element-horizontal
                                  label=${msg("Verification Certificate")}
                                  name="verificationKp"
                              >
                                  ${AKCertificateSearch({ name: "verificationKp", value: provider.verificationKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes })}
                                  <p class="pf-c-form__helper-text">
                                      ${msg(
                                          "When selected, incoming assertion's Signatures will be validated against this certificate. To allow unsigned Requests, leave on default.",
                                      )}
                                  </p>
                              </ak-form-element-horizontal>
                          `
                        : html`${renderKeyRingFixed(
                              "verificationKpRing",
                              provider.verificationKpRing,
                              msg("Verification Key ring"),
                          )}`
                }

                <!-- Encryption -->
                ${keyed(
                    keyModeRevision ?? 0,
                    html`<ak-radio-input
                        label=${msg("Encryption key source")}
                        name="encryptionKeyMode"
                        .options=${keyModeOptions}
                        .value=${encryptionKeyMode}
                        help=${msg("Choose a single certificate or a key ring for encryption.")}
                        @change=${setEncryptionKeyMode}
                    >
                    </ak-radio-input>`,
                )}
                ${
                    encryptionKeyMode === "kp"
                        ? html`
                              <ak-form-element-horizontal
                                  label=${msg("Encryption Certificate")}
                                  name="encryptionKp"
                              >
                                  ${AKCertificateSearch({ name: "encryptionKp", value: provider.encryptionKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes, onChange: setHasEncryptionKp })}
                                  <p class="pf-c-form__helper-text">
                                      ${msg(
                                          "When selected, assertions will be encrypted using this keypair.",
                                      )}
                                  </p>
                              </ak-form-element-horizontal>
                          `
                        : html`${renderKeyRingFixed(
                              "encryptionKpRing",
                              provider.encryptionKpRing,
                              msg("Encryption Key ring"),
                          )}`
                }
                ${
                    (encryptionKeyMode === "kp" ? hasEncryptionKp : !!provider.encryptionKpRing)
                        ? html`<ak-form-element-horizontal
                              label=${msg("Encryption algorithm")}
                              required
                              name="encryptionAlgorithm"
                          >
                              <select class="pf-c-form-control">
                                  ${encryptionAlgorithmOptions.map(
                                      (opt) => html`
                                          <option
                                              value=${opt.value}
                                              ?selected=${
                                                  provider?.encryptionAlgorithm === opt.value ||
                                                  (!provider?.encryptionAlgorithm && opt.default)
                                              }
                                          >
                                              ${opt.label}
                                          </option>
                                      `,
                                  )}
                              </select>
                              <p class="pf-c-form__helper-text">
                                  ${msg("Block cipher used to encrypt the assertion.")}
                              </p>
                          </ak-form-element-horizontal>`
                        : nothing
                }

                <ak-form-element-horizontal
                    label=${msg("Property mappings")}
                    name="propertyMappings"
                >
                    <ak-dual-select-dynamic-selected
                        .provider=${propertyMappingsProvider}
                        .selector=${propertyMappingsSelector(provider.propertyMappings)}
                        available-label=${msg("Available User Property Mappings")}
                        selected-label=${msg("Selected User Property Mappings")}
                    ></ak-dual-select-dynamic-selected>
                </ak-form-element-horizontal>
                ${AKNameIDMappingField({ value: provider.nameIdMapping })}
                ${AKAuthnContextClassRefMappingField({ value: provider.authnContextClassRefMapping })}

                <ak-text-input
                    name="assertionValidNotBefore"
                    label=${msg("Assertion valid not before")}
                    value="${provider.assertionValidNotBefore || "minutes=-5"}"
                    required
                    .errorMessages=${errors.assertionValidNotBefore}
                    help=${msg("Configure the maximum allowed time drift for an assertion.")}
                ></ak-text-input>

                <ak-text-input
                    name="assertionValidNotOnOrAfter"
                    label=${msg("Assertion valid not on or after")}
                    value="${provider.assertionValidNotOnOrAfter || "minutes=5"}"
                    required
                    .errorMessages=${errors.assertionValidNotBefore}
                    help=${msg("Assertion not valid on or after current time + this value.")}
                ></ak-text-input>

                <ak-text-input
                    name="sessionValidNotOnOrAfter"
                    label=${msg("Session valid not on or after")}
                    value="${provider.sessionValidNotOnOrAfter || "minutes=86400"}"
                    required
                    .errorMessages=${errors.sessionValidNotOnOrAfter}
                    help=${msg("Session not valid on or after current time + this value.")}
                ></ak-text-input>

                <ak-text-input
                    name="defaultRelayState"
                    label=${msg("Default relay state")}
                    value="${provider.defaultRelayState || ""}"
                    .errorMessages=${errors.sessionValidNotOnOrAfter}
                    help=${msg(
                        "When using IDP-initiated logins, the relay state will be set to this value.",
                    )}
                ></ak-text-input>
                <ak-text-input
                    label=${msg("EntityID/Issuer override")}
                    name="issuerOverride"
                    value="${ifDefined(provider.issuerOverride ?? undefined)}"
                    .errorMessages=${errors.issuerOverride}
                    help=${msg(
                        "Sets a custom EntityID/Issuer to override the authentik generated default.",
                    )}
                ></ak-text-input>
                <ak-radio-input
                    label=${msg("Service Provider Binding")}
                    name="spBinding"
                    .options=${serviceProviderBindingOptions}
                    .value=${provider.spBinding ?? SAMLBindingsEnum.Post}
                    help=${msg(
                        "Determines how authentik sends the response back to the Service Provider.",
                    )}
                ></ak-radio-input>
                <ak-switch-input
                    name="ignoreForceAuthn"
                    label=${msg("Ignore ForceAuthn")}
                    ?checked=${provider.ignoreForceAuthn ?? false}
                    help=${msg(
                        "When enabled, the ForceAuthn attribute set by the Service Provider is ignored and an existing session is used. When disabled, ForceAuthn requires the user to re-authenticate.",
                    )}
                ></ak-switch-input>
                <ak-form-element-horizontal
                    label=${msg("Default NameID Policy")}
                    required
                    name="defaultNameIdPolicy"
                >
                    <select class="pf-c-form-control">
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatPersistent}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatPersistent
                            }
                        >
                            ${msg("Persistent")}
                        </option>
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatEmailAddress}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatEmailAddress
                            }
                        >
                            ${msg("Email address")}
                        </option>
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatWindowsDomainQualifiedName}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatWindowsDomainQualifiedName
                            }
                        >
                            ${msg("Windows")}
                        </option>
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatX509SubjectName}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatX509SubjectName
                            }
                        >
                            ${msg("X509 Subject")}
                        </option>
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatTransient}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatTransient
                            }
                        >
                            ${msg("Transient")}
                        </option>
                        <option
                            value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatUnspecified}
                            ?selected=${
                                provider?.defaultNameIdPolicy ===
                                SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatUnspecified
                            }
                        >
                            ${msg("Unspecified")}
                        </option>
                    </select>
                    <p class="pf-c-form__helper-text">
                        ${msg(
                            "Configure the default NameID Policy used by IDP-initiated logins and when an incoming assertion doesn't specify a NameID Policy (also applies when using a custom NameID Mapping).",
                        )}
                    </p>
                </ak-form-element-horizontal>

                <ak-form-element-horizontal
                    label=${msg("Digest algorithm")}
                    required
                    name="digestAlgorithm"
                >
                    <select class="pf-c-form-control">
                        ${digestAlgorithmOptions.map(
                            (opt) => html`
                                <option
                                    value=${opt.value}
                                    ?selected=${
                                        provider?.digestAlgorithm === opt.value ||
                                        (!provider?.digestAlgorithm && opt.default)
                                    }
                                >
                                    ${opt.label}
                                </option>
                            `,
                        )}
                    </select>
                </ak-form-element-horizontal>

                <ak-form-element-horizontal
                    label=${msg("Signature algorithm")}
                    required
                    name="signatureAlgorithm"
                >
                    <select class="pf-c-form-control">
                        ${availableHashes.map((hash) => {
                            const algorithmValue = retrieveSignatureAlgorithm(keyType, hash);

                            if (!algorithmValue) return nothing;

                            // Default to sha256 or selected sha algorithm if valid
                            // when switching selected certs
                            const isCurrentAlgorithmAvailable = availableHashes.some(
                                (h) =>
                                    retrieveSignatureAlgorithm(keyType, h) ===
                                    provider?.signatureAlgorithm,
                            );

                            return html`
                                <option
                                    value=${algorithmValue}
                                    ?selected=${
                                        provider?.signatureAlgorithm === algorithmValue ||
                                        (!isCurrentAlgorithmAvailable &&
                                            hash === DEFAULT_HASH_ALGORITHM)
                                    }
                                >
                                    ${hash}
                                </option>
                            `;
                        })}
                    </select>
                </ak-form-element-horizontal>
            </div>
        </ak-form-group>

        <ak-form-group label="${msg("Machine-to-Machine authentication settings")}">
            <div class="pf-c-form">
                <ak-form-element-horizontal
                    label=${msg("Federated OAuth2/OpenID Providers")}
                    name="jwtFederationProviders"
                >
                    <ak-dual-select-dynamic-selected
                        .provider=${oauth2ProvidersProvider}
                        .selector=${oauth2ProvidersSelector(provider.jwtFederationProviders)}
                        available-label=${msg("Available Providers")}
                        selected-label=${msg("Selected Providers")}
                    ></ak-dual-select-dynamic-selected>
                    <p class="pf-c-form__helper-text">
                        ${msg(
                            "Selected providers can exchange their JWTs for a SAML Response of this provider via token exchange.",
                        )}
                    </p>
                </ak-form-element-horizontal>
            </div>
        </ak-form-group>`;
}
