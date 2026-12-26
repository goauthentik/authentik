import "#components/ak-file-search-input";
import "#components/ak-radio-input";
import "#components/ak-slug-input";
import "#components/ak-text-input";
import "#components/ak-switch-input";
import "#elements/ak-dual-select/ak-dual-select-dynamic-selected-provider";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";
import "#elements/forms/ModalForm";
import "#elements/forms/Radio";
import "#elements/ak-toggle-group";
import "#elements/utils/TimeDeltaHelp";
import "#admin/common/ak-crypto-keyring-manager-form";
import { propertyMappingsProvider, propertyMappingsSelector } from "./SAMLSourceFormHelpers.js";

import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { ToggleGroupEvent } from "#elements/ak-toggle-group";
import type { RadioChangeEventDetail, RadioOption } from "#elements/forms/Radio";
import type { SearchSelectChangeEvent } from "#elements/forms/SearchSelect/events";

import { AKCertificateSearch } from "#admin/common/AKCertificateSearch";
import { XMLSigningKeyTypes } from "#admin/common/certificate-key-types";
import { iconHelperText, placeholderHelperText } from "#admin/helperText";
import { policyEngineModes } from "#admin/policies/PolicyEngineModes";
import { BaseSourceForm } from "#admin/sources/BaseSourceForm";
import {
    AKSourceAuthenticationFlowField,
    AKSourceEnrollmentFlowField,
    AKSourcePreAuthenticationFlowField,
} from "#admin/sources/components/flow-fields";
import { GroupMatchingModeToLabel, UserMatchingModeToLabel } from "#admin/sources/oauth/utils";

import {
    BindingTypeEnum,
    DigestAlgorithmEnum,
    GroupMatchingModeEnum,
    SAMLNameIDPolicyEnum,
    SAMLSource,
    SignatureAlgorithmEnum,
    SourcesApi,
    UsageEnum,
    UserMatchingModeEnum,
    CertificateKeyPair,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing, TemplateResult } from "lit";
import { customElement, state } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";
import { keyed } from "lit/directives/keyed.js";

enum ConfigurationMode {
    Manual = "manual",
    Metadata = "metadata",
    File = "file",
}

type KeyMode = "kp" | "ring";

type KeyUsage = "signing" | "verification" | "encryption";

const keyModeOptions: RadioOption<KeyMode>[] = [
    { label: msg("Single keypair"), value: "kp", default: true },
    { label: msg("Key ring"), value: "ring" },
];

/**
 * Shows the key ring bound to the source, with a modal to manage its keys.
 * A ring is created by applying the metadata (see the SAML source metadata import),
 * so without one only a hint is shown.
 */
function renderKeyRingFixed(
    fieldName: "verificationKpRing" | "encryptionKpRing" | "signingKpRing",
    ringUuid: string | undefined | null,
    label: string,
): TemplateResult {
    return html`
        <ak-form-element-horizontal label=${label} name=${fieldName}>
            <div class="pf-c-input-group" style="width: 100%;">
                ${
                    ringUuid
                        ? html`
                              <ak-forms-modal size=${PFSize.XLarge}>
                                  <span slot="header">${msg("Manage key ring")}</span>
                                  <span slot="submit">${msg("Save")}</span>

                                  <ak-crypto-keyring-manager-form
                                      slot="form"
                                      ring-uuid=${ringUuid}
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
                    ringUuid
                        ? msg("This ring is bound to this source.")
                        : msg("No ring is attached yet. Apply metadata to create one.")
                }
            </p>
        </ak-form-element-horizontal>
    `;
}

@customElement("ak-source-saml-form")
export class SAMLSourceForm extends BaseSourceForm<SAMLSource> {
    protected endpoints = {
        load: (slug: string) => aki(SourcesApi).sourcesSamlRetrieve({ slug }),
        create: (sAMLSourceRequest: SAMLSource) =>
            aki(SourcesApi).sourcesSamlCreate({ sAMLSourceRequest }),
        update: (slug: string, sAMLSourceRequest: SAMLSource) =>
            aki(SourcesApi).sourcesSamlUpdate({ slug, sAMLSourceRequest }),
    };

    @state()
    protected hasSigningCert = false;

    @state()
    protected configurationMode: ConfigurationMode = ConfigurationMode.Manual;

    /** Bumped to re-create the key mode radios, so they go back to the current mode. */
    @state()
    protected keyModeRevision = 0;

    @state()
    protected signingKeyMode: KeyMode = "kp";

    @state()
    protected verificationKeyMode: KeyMode = "kp";

    @state()
    protected encryptionKeyMode: KeyMode = "kp";

    public override reset(): void {
        super.reset();

        this.hasSigningCert = false;
        this.configurationMode = ConfigurationMode.Manual;
        this.signingKeyMode = "kp";
        this.verificationKeyMode = "kp";
        this.encryptionKeyMode = "kp";
    }

    protected override assignInstance(instance: SAMLSource | null): void {
        super.assignInstance(instance);

        this.configurationMode = instance?.metadataUrl
            ? ConfigurationMode.Metadata
            : ConfigurationMode.Manual;

        // A source uses either a single keypair or a ring per usage; start from whatever is bound.
        this.signingKeyMode = instance?.signingKpRing ? "ring" : "kp";
        this.verificationKeyMode = instance?.verificationKpRing ? "ring" : "kp";
        this.encryptionKeyMode = instance?.encryptionKpRing ? "ring" : "kp";
    }

    /**
     * Whether the assertion/response signature options apply. In metadata mode the
     * verification certificate comes from the metadata, so they always apply there.
     */
    protected keyModeOf(usage: KeyUsage): KeyMode {
        switch (usage) {
            case "signing":
                return this.signingKeyMode;
            case "verification":
                return this.verificationKeyMode;
            case "encryption":
                return this.encryptionKeyMode;
        }
    }

    protected setKeyModeOf(usage: KeyUsage, mode: KeyMode): void {
        switch (usage) {
            case "signing":
                this.signingKeyMode = mode;
                break;
            case "verification":
                this.verificationKeyMode = mode;
                break;
            case "encryption":
                this.encryptionKeyMode = mode;
                break;
        }
    }

    protected boundRingOf(usage: KeyUsage): string | null | undefined {
        switch (usage) {
            case "signing":
                return this.instance?.signingKpRing;
            case "verification":
                return this.instance?.verificationKpRing;
            case "encryption":
                return this.instance?.encryptionKpRing;
        }
    }

    /**
     * Switching a usage from its key ring to a single keypair unlinks the ring, and saving
     * deletes it (its keys stay). Ask first when a ring is actually bound.
     */
    protected keyModeChanged(usage: KeyUsage, next: KeyMode): void {
        const unlinksRing =
            next === "kp" && this.keyModeOf(usage) === "ring" && !!this.boundRingOf(usage);

        const confirmed =
            !unlinksRing ||
            window.confirm(
                msg(
                    "Switching to a single keypair removes this source's key ring when you save. The keys stay in the certificate list. Continue?",
                ),
            );

        if (confirmed) {
            this.setKeyModeOf(usage, next);
        } else {
            // The radio already shows the clicked option. Re-create it on the current mode.
            this.keyModeRevision += 1;
        }
    }

    protected hasVerificationSource(): boolean {
        if (this.configurationMode !== ConfigurationMode.Manual) {
            return true;
        }

        if (this.verificationKeyMode === "kp") {
            return this.hasSigningCert;
        }

        return !!this.instance?.verificationKpRing;
    }

    protected override async send(data: SAMLSource): Promise<SAMLSource> {
        // Only the fields of the active mode are rendered, so the metadata URL has to be
        // cleared explicitly, otherwise the manual settings would keep being overwritten.
        if (this.configurationMode !== ConfigurationMode.Metadata) {
            data.metadataUrl = "";
        }

        // Clear the counterpart of the selected key source, so a single keypair and a
        // ring are never both bound to the same usage.
        if (this.signingKeyMode === "kp") {
            data.signingKpRing = null;
        } else {
            data.signingKp = null;
        }

        if (this.encryptionKeyMode === "kp") {
            data.encryptionKpRing = null;
        } else {
            data.encryptionKp = null;
        }

        // The verification rings are managed by the metadata sync in metadata mode, so only
        // touch them when the verification certificate is entered by hand.
        if (this.configurationMode === ConfigurationMode.Manual) {
            if (this.verificationKeyMode === "kp") {
                data.verificationKpRing = null;
            } else {
                data.verificationKp = null;
            }
        }

        const metadataFile =
            this.renderRoot
                .querySelector<HTMLInputElement>('input[type="file"][name="metadataFile"]')
                ?.files?.item(0) ?? null;

        const saved = (await super.send(data)) as SAMLSource;

        // A metadata file is applied once, after the settings are saved.
        if (metadataFile) {
            await aki(SourcesApi).sourcesSamlImportMetadataCreate({
                source: saved.pk,
                name: saved.name,
                file: metadataFile,
                signingCertificate: data.metadataTrustKp || undefined,
            });
        }

        return saved;
    }

    setHasSigningCert({ detail }: SearchSelectChangeEvent<CertificateKeyPair>): void {
        this.hasSigningCert = !!detail.value;
    }

    renderHasSigningCert(): TemplateResult {
        return html`<ak-switch-input
                name="signedAssertion"
                label=${msg("Verify Assertion Signature")}
                ?checked=${this.instance?.signedAssertion ?? true}
                help=${msg(
                    "When enabled, authentik will look for a Signature inside of the Assertion element.",
                )}
            ></ak-switch-input>
            <ak-switch-input
                name="signedResponse"
                label=${msg("Verify Response Signature")}
                ?checked=${this.instance?.signedResponse ?? false}
                help=${msg(
                    "When enabled, authentik will look for a Signature inside of the Response element.",
                )}
            ></ak-switch-input>`;
    }

    protected renderManualSettings(): TemplateResult {
        return html`<ak-form-element-horizontal label=${msg("SSO URL")} required name="ssoUrl">
                <input
                    type="text"
                    value="${ifDefined(this.instance?.ssoUrl)}"
                    class="pf-c-form-control"
                    required
                />
                <p class="pf-c-form__helper-text">
                    ${msg("URL that the initial Login request is sent to.")}
                </p>
            </ak-form-element-horizontal>
            <ak-form-element-horizontal label=${msg("SLO URL")} name="sloUrl">
                <input
                    type="text"
                    value="${ifDefined(this.instance?.sloUrl || "")}"
                    class="pf-c-form-control"
                />
                <p class="pf-c-form__helper-text">
                    ${msg("Optional URL if the IDP supports Single-Logout.")}
                </p>
            </ak-form-element-horizontal>
            <ak-form-element-horizontal label=${msg("Binding Type")} required name="bindingType">
                <ak-radio
                    .options=${[
                        {
                            label: msg("Redirect binding"),
                            value: BindingTypeEnum.Redirect,
                            default: true,
                        },
                        {
                            label: msg("Post-auto binding"),
                            value: BindingTypeEnum.PostAuto,
                            description: html`${msg(
                                "Post binding but the request is automatically sent and the user doesn't have to confirm.",
                            )}`,
                        },
                        {
                            label: msg("Post binding"),
                            value: BindingTypeEnum.Post,
                        },
                    ]}
                    .value=${this.instance?.bindingType}
                >
                </ak-radio>
            </ak-form-element-horizontal>
            ${keyed(
                this.keyModeRevision,
                html`<ak-radio-input
                    label=${msg("Verification key source")}
                    .options=${keyModeOptions}
                    .value=${this.verificationKeyMode}
                    help=${msg("Use a single certificate or a key ring to validate incoming signatures.")}
                    @change=${(ev: CustomEvent<RadioChangeEventDetail<KeyMode>>) => {
                        this.keyModeChanged("verification", ev.detail.value);
                    }}
                ></ak-radio-input>`,
            )}
            ${
                this.verificationKeyMode === "kp"
                    ? html`<ak-form-element-horizontal
                          label=${msg("Verification Certificate")}
                          name="verificationKp"
                      >
                          ${AKCertificateSearch({ name: "verificationKp", value: this.instance?.verificationKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes, onChange: this.setHasSigningCert })}
                          <p class="pf-c-form__helper-text">
                              ${msg(
                                  "When selected, incoming assertion's Signatures will be validated against this certificate. To allow unsigned Requests, leave on default.",
                              )}
                          </p>
                      </ak-form-element-horizontal>`
                    : renderKeyRingFixed(
                          "verificationKpRing",
                          this.instance?.verificationKpRing,
                          msg("Verification Key ring"),
                      )
            }
            ${this.hasVerificationSource() ? this.renderHasSigningCert() : nothing}`;
    }

    protected renderMetadataSettings(): TemplateResult {
        return html`<ak-text-input
                name="metadataUrl"
                label=${msg("Metadata URL")}
                placeholder=${msg("https://...")}
                input-hint="code"
                inputmode="url"
                required
                value="${ifDefined(this.instance?.metadataUrl)}"
                help=${msg(
                    "URL of the Identity Provider's metadata. The SSO URL, SLO URL, binding, NameID policy and verification certificate are filled in from it and periodically updated.",
                )}
            ></ak-text-input>
            <ak-switch-input
                name="metadataPeriodicUpdate"
                label=${msg("Update from metadata periodically")}
                ?checked=${this.instance?.metadataPeriodicUpdate ?? true}
                help=${msg(
                    "When turned off, the metadata URL is not checked again. The current settings stay as they are.",
                )}
            ></ak-switch-input>
            ${
                this.instance?.verificationKpRing
                    ? renderKeyRingFixed(
                          "verificationKpRing",
                          this.instance.verificationKpRing,
                          msg("Verification Key ring"),
                      )
                    : nothing
            }
            <ak-form-element-horizontal label=${msg("Trust certificate")} name="metadataTrustKp">
                ${AKCertificateSearch({ name: "metadataTrustKp", value: this.instance?.metadataTrustKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes })}
                <p class="pf-c-form__helper-text">
                    ${msg("When set, the metadata must be signed by this certificate, also on periodic updates.")}
                </p>
            </ak-form-element-horizontal>
            <ak-switch-input
                name="metadataAcceptPublishedCerts"
                label=${msg("Accept certificates in the metadata")}
                ?checked=${this.instance?.metadataAcceptPublishedCerts ?? true}
                help=${msg(
                    "If no trust certificate is set, check the signature against the certificates in the metadata itself. When turned off, the metadata is accepted only with a trust certificate.",
                )}
            ></ak-switch-input>
            ${this.renderHasSigningCert()}`;
    }

    protected renderFileSettings(): TemplateResult {
        return html`<ak-form-element-horizontal label=${msg("Metadata file")} name="metadataFile">
                <input type="file" class="pf-c-form-control" accept=".xml" required />
                <p class="pf-c-form__helper-text">
                    ${msg("The selected XML file is applied once when you save. It is not updated periodically.")}
                </p>
            </ak-form-element-horizontal>
            <ak-form-element-horizontal label=${msg("Trust certificate")} name="metadataTrustKp">
                ${AKCertificateSearch({ name: "metadataTrustKp", value: this.instance?.metadataTrustKp, noKey: true, allowedKeyTypes: XMLSigningKeyTypes })}
                <p class="pf-c-form__helper-text">
                    ${msg("When set, the metadata must be signed by this certificate.")}
                </p>
            </ak-form-element-horizontal>
            <ak-switch-input
                name="metadataAcceptPublishedCerts"
                label=${msg("Accept certificates in the metadata")}
                ?checked=${this.instance?.metadataAcceptPublishedCerts ?? true}
                help=${msg(
                    "If no trust certificate is set, check the signature against the certificates in the metadata itself. When turned off, the metadata is accepted only with a trust certificate.",
                )}
            ></ak-switch-input>
            ${this.renderHasSigningCert()}`;
    }

    protected override renderForm(): TemplateResult {
        return html`<ak-text-input
                label=${msg("Source Name")}
                placeholder=${msg("Type a name for this source...")}
                required
                name="name"
                value="${ifDefined(this.instance?.name)}"
            ></ak-text-input>
            <ak-slug-input
                name="slug"
                placeholder=${msg("e.g. my-saml-source")}
                value=${ifDefined(this.instance?.slug)}
                label=${msg("Slug")}
                required
                input-hint="code"
            ></ak-slug-input>
            <ak-switch-input
                name="enabled"
                label=${msg("Enabled")}
                ?checked=${this.instance?.enabled ?? true}
            ></ak-switch-input>
            <ak-switch-input
                name="promoted"
                label=${msg("Promoted")}
                ?checked=${this.instance?.promoted ?? false}
                help=${msg(
                    "When enabled, this source will be displayed as a prominent button on the login page, instead of a small icon.",
                )}
            ></ak-switch-input>
            <ak-form-element-horizontal
                label=${msg("User matching mode")}
                required
                name="userMatchingMode"
            >
                <select class="pf-c-form-control">
                    <option
                        value=${UserMatchingModeEnum.Identifier}
                        ?selected=${
                            this.instance?.userMatchingMode === UserMatchingModeEnum.Identifier
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.Identifier)}
                    </option>
                    <option
                        value=${UserMatchingModeEnum.EmailLink}
                        ?selected=${
                            this.instance?.userMatchingMode === UserMatchingModeEnum.EmailLink
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.EmailLink)}
                    </option>
                    <option
                        value=${UserMatchingModeEnum.EmailDeny}
                        ?selected=${
                            this.instance?.userMatchingMode === UserMatchingModeEnum.EmailDeny
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.EmailDeny)}
                    </option>
                    <option
                        value=${UserMatchingModeEnum.UsernameLink}
                        ?selected=${
                            this.instance?.userMatchingMode === UserMatchingModeEnum.UsernameLink
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.UsernameLink)}
                    </option>
                    <option
                        value=${UserMatchingModeEnum.UsernameDeny}
                        ?selected=${
                            this.instance?.userMatchingMode === UserMatchingModeEnum.UsernameDeny
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.UsernameDeny)}
                    </option>
                </select>
            </ak-form-element-horizontal>
            <ak-form-element-horizontal
                label=${msg("Group matching mode")}
                required
                name="groupMatchingMode"
            >
                <select class="pf-c-form-control">
                    <option
                        value=${GroupMatchingModeEnum.Identifier}
                        ?selected=${
                            this.instance?.groupMatchingMode === GroupMatchingModeEnum.Identifier
                        }
                    >
                        ${UserMatchingModeToLabel(UserMatchingModeEnum.Identifier)}
                    </option>
                    <option
                        value=${GroupMatchingModeEnum.NameLink}
                        ?selected=${
                            this.instance?.groupMatchingMode === GroupMatchingModeEnum.NameLink
                        }
                    >
                        ${GroupMatchingModeToLabel(GroupMatchingModeEnum.NameLink)}
                    </option>
                    <option
                        value=${GroupMatchingModeEnum.NameDeny}
                        ?selected=${
                            this.instance?.groupMatchingMode === GroupMatchingModeEnum.NameDeny
                        }
                    >
                        ${GroupMatchingModeToLabel(GroupMatchingModeEnum.NameDeny)}
                    </option>
                </select>
            </ak-form-element-horizontal>
            <ak-file-search-input
                name="icon"
                label=${msg("Icon")}
                .value=${this.instance?.icon}
                .usage=${UsageEnum.Media}
                blankable
                help=${iconHelperText}
            ></ak-file-search-input>

            <ak-form-group open label="${msg("Protocol settings")}">
                <div class="pf-c-form">
                    <div class="pf-c-card pf-m-selectable pf-m-selected">
                        <div class="pf-c-card__body">
                            <ak-toggle-group
                                value=${this.configurationMode}
                                @ak-toggle=${(ev: ToggleGroupEvent<ConfigurationMode>) => {
                                    this.configurationMode = ev.value;
                                }}
                            >
                                <option value=${ConfigurationMode.Manual}>
                                    ${msg("Manual configuration")}
                                </option>
                                <option value=${ConfigurationMode.Metadata}>
                                    ${msg("Metadata URL")}
                                </option>
                                <option value=${ConfigurationMode.File}>
                                    ${msg("Metadata file")}
                                </option>
                            </ak-toggle-group>
                        </div>
                        <div class="pf-c-card__footer">
                            <div class="pf-c-form">
                                ${
                                    this.configurationMode === ConfigurationMode.Metadata
                                        ? this.renderMetadataSettings()
                                        : this.configurationMode === ConfigurationMode.File
                                          ? this.renderFileSettings()
                                          : this.renderManualSettings()
                                }
                            </div>
                        </div>
                    </div>
                    ${keyed(
                        this.keyModeRevision,
                        html`<ak-radio-input
                            label=${msg("Signing key source")}
                            .options=${keyModeOptions}
                            .value=${this.signingKeyMode}
                            help=${msg("Use a single keypair or a key ring to sign outgoing requests.")}
                            @change=${(ev: CustomEvent<RadioChangeEventDetail<KeyMode>>) => {
                                this.keyModeChanged("signing", ev.detail.value);
                            }}
                        ></ak-radio-input>`,
                    )}
                    ${
                        this.signingKeyMode === "kp"
                            ? html`<ak-form-element-horizontal
                                  label=${msg("Signing keypair")}
                                  name="signingKp"
                              >
                                  ${AKCertificateSearch({ name: "signingKp", value: this.instance?.signingKp, allowedKeyTypes: XMLSigningKeyTypes })}
                                  <p class="pf-c-form__helper-text">
                                      ${msg(
                                          "Keypair which is used to sign outgoing requests. Leave empty to disable signing.",
                                      )}
                                  </p>
                              </ak-form-element-horizontal>`
                            : renderKeyRingFixed(
                                  "signingKpRing",
                                  this.instance?.signingKpRing,
                                  msg("Signing Key ring"),
                              )
                    }
                </div>
            </ak-form-group>
            <ak-form-group label="${msg("Advanced protocol settings")}">
                <div class="pf-c-form">
                    <ak-switch-input
                        name="allowIdpInitiated"
                        label=${msg(" Allow IDP-initiated logins")}
                        ?checked=${this.instance?.allowIdpInitiated ?? false}
                        help=${msg(
                            "Allows authentication flows initiated by the IdP. This can be a security risk, as no validation of the request ID is done.",
                        )}
                    ></ak-switch-input>
                    <ak-switch-input
                        name="forceAuthn"
                        label=${msg("Force authentication")}
                        ?checked=${!!this.instance?.forceAuthn}
                        help=${msg(
                            "When enabled, the IdP is requested to force re-authentication of the user, even if the user has an existing session.",
                        )}
                    ></ak-switch-input>
                    <ak-form-element-horizontal
                        label=${msg("Issuer override")}
                        name="issuerOverride"
                    >
                        <input
                            type="text"
                            value="${ifDefined(this.instance?.issuerOverride)}"
                            class="pf-c-form-control"
                        />
                        <p class="pf-c-form__helper-text">
                            ${msg("Also known as Entity ID. Defaults to the Metadata URL.")}
                        </p>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("NameID Policy")}
                        required
                        name="nameIdPolicy"
                    >
                        <select class="pf-c-form-control">
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatPersistent}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatPersistent
                                }
                            >
                                ${msg("Persistent")}
                            </option>
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatEmailAddress}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatEmailAddress
                                }
                            >
                                ${msg("Email address")}
                            </option>
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatWindowsDomainQualifiedName}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatWindowsDomainQualifiedName
                                }
                            >
                                ${msg("Windows")}
                            </option>
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatX509SubjectName}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatX509SubjectName
                                }
                            >
                                ${msg("X509 Subject")}
                            </option>
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatTransient}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml20NameidFormatTransient
                                }
                            >
                                ${msg("Transient")}
                            </option>
                            <option
                                value=${SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatUnspecified}
                                ?selected=${
                                    this.instance?.nameIdPolicy ===
                                    SAMLNameIDPolicyEnum.UrnOasisNamesTcSaml11NameidFormatUnspecified
                                }
                            >
                                ${msg("Unspecified")}
                            </option>
                        </select>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal label=${msg("User path")} name="userPathTemplate">
                        <input
                            type="text"
                            value="${
                                this.instance?.userPathTemplate ?? "goauthentik.io/sources/%(slug)s"
                            }"
                            class="pf-c-form-control"
                        />
                        <p class="pf-c-form__helper-text">${placeholderHelperText}</p>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("Delete temporary users after")}
                        required
                        name="temporaryUserDeleteAfter"
                    >
                        <input
                            type="text"
                            value="${this.instance?.temporaryUserDeleteAfter || "days=1"}"
                            class="pf-c-form-control"
                            required
                        />
                        <p class="pf-c-form__helper-text">
                            ${msg(
                                "Time offset when temporary users should be deleted. This only applies if your IDP uses the NameID Format 'transient', and the user doesn't log out manually.",
                            )}
                        </p>
                        <ak-utils-time-delta-help></ak-utils-time-delta-help>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("Digest algorithm")}
                        required
                        name="digestAlgorithm"
                    >
                        <ak-radio
                            .options=${[
                                {
                                    label: "SHA1",
                                    value: DigestAlgorithmEnum.HttpWwwW3Org200009Xmldsigsha1,
                                },
                                {
                                    label: "SHA256",
                                    value: DigestAlgorithmEnum.HttpWwwW3Org200104Xmlencsha256,
                                    default: true,
                                },
                                {
                                    label: "SHA384",
                                    value: DigestAlgorithmEnum.HttpWwwW3Org200104XmldsigMoresha384,
                                },
                                {
                                    label: "SHA512",
                                    value: DigestAlgorithmEnum.HttpWwwW3Org200104Xmlencsha512,
                                },
                            ]}
                            .value=${this.instance?.digestAlgorithm}
                        >
                        </ak-radio>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("Signature algorithm")}
                        required
                        name="signatureAlgorithm"
                    >
                        <ak-radio
                            .options=${[
                                {
                                    label: "RSA-SHA1",
                                    value: SignatureAlgorithmEnum.HttpWwwW3Org200009XmldsigrsaSha1,
                                },
                                {
                                    label: "RSA-SHA256",
                                    value: SignatureAlgorithmEnum.HttpWwwW3Org200104XmldsigMorersaSha256,
                                    default: true,
                                },
                                {
                                    label: "RSA-SHA384",
                                    value: SignatureAlgorithmEnum.HttpWwwW3Org200104XmldsigMorersaSha384,
                                },
                                {
                                    label: "RSA-SHA512",
                                    value: SignatureAlgorithmEnum.HttpWwwW3Org200104XmldsigMorersaSha512,
                                },
                                {
                                    label: "DSA-SHA1",
                                    value: SignatureAlgorithmEnum.HttpWwwW3Org200009XmldsigdsaSha1,
                                },
                            ]}
                            .value=${this.instance?.signatureAlgorithm}
                        >
                        </ak-radio>
                    </ak-form-element-horizontal>
                    ${keyed(
                        this.keyModeRevision,
                        html`<ak-radio-input
                            label=${msg("Encryption key source")}
                            .options=${keyModeOptions}
                            .value=${this.encryptionKeyMode}
                            help=${msg("Use a single certificate or a key ring to decrypt assertions.")}
                            @change=${(ev: CustomEvent<RadioChangeEventDetail<KeyMode>>) => {
                                this.keyModeChanged("encryption", ev.detail.value);
                            }}
                        ></ak-radio-input>`,
                    )}
                    ${
                        this.encryptionKeyMode === "kp"
                            ? html`<ak-form-element-horizontal
                                  label=${msg("Encryption Certificate")}
                                  name="encryptionKp"
                              >
                                  ${AKCertificateSearch({ name: "encryptionKp", value: this.instance?.encryptionKp, allowedKeyTypes: XMLSigningKeyTypes })}
                                  <p class="pf-c-form__helper-text">
                                      ${msg(
                                          "When selected, encrypted assertions will be decrypted using this keypair.",
                                      )}
                                  </p>
                              </ak-form-element-horizontal>`
                            : renderKeyRingFixed(
                                  "encryptionKpRing",
                                  this.instance?.encryptionKpRing,
                                  msg("Encryption Key ring"),
                              )
                    }
                </div>
            </ak-form-group>
            <ak-form-group open label="${msg("SAML Attribute mapping")}">
                <div class="pf-c-form">
                    <ak-form-element-horizontal
                        label=${msg("User Property Mappings")}
                        name="userPropertyMappings"
                    >
                        <ak-dual-select-dynamic-selected
                            .provider=${propertyMappingsProvider}
                            .selector=${propertyMappingsSelector(
                                this.instance?.userPropertyMappings,
                            )}
                            available-label="${msg("Available User Property Mappings")}"
                            selected-label="${msg("Selected User Property Mappings")}"
                        ></ak-dual-select-dynamic-selected>
                        <p class="pf-c-form__helper-text">
                            ${msg("Property mappings for user creation.")}
                        </p>
                    </ak-form-element-horizontal>
                    <ak-form-element-horizontal
                        label=${msg("Group Property Mappings")}
                        name="groupPropertyMappings"
                    >
                        <ak-dual-select-dynamic-selected
                            .provider=${propertyMappingsProvider}
                            .selector=${propertyMappingsSelector(
                                this.instance?.groupPropertyMappings,
                            )}
                            available-label="${msg("Available Group Property Mappings")}"
                            selected-label="${msg("Selected Group Property Mappings")}"
                        ></ak-dual-select-dynamic-selected>
                        <p class="pf-c-form__helper-text">
                            ${msg("Property mappings for group creation.")}
                        </p>
                    </ak-form-element-horizontal>
                </div>
            </ak-form-group>
            <ak-form-group label="${msg("Flow settings")}">
                <div class="pf-c-form">
                    ${AKSourcePreAuthenticationFlowField({ value: this.instance?.preAuthenticationFlow, sourcePk: this.instance?.pk })}
                    ${AKSourceAuthenticationFlowField({ value: this.instance?.authenticationFlow, sourcePk: this.instance?.pk })}
                    ${AKSourceEnrollmentFlowField({ value: this.instance?.enrollmentFlow, sourcePk: this.instance?.pk })}
                </div>
            </ak-form-group>
            <ak-form-group label=${msg("Advanced settings")}>
                <div class="pf-c-form">
                    <ak-form-element-horizontal
                        label=${msg("Policy engine mode")}
                        required
                        name="policyEngineMode"
                    >
                        <ak-radio
                            .options=${policyEngineModes}
                            .value=${this.instance?.policyEngineMode}
                        >
                        </ak-radio>
                    </ak-form-element-horizontal>
                </div>
            </ak-form-group>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-source-saml-form": SAMLSourceForm;
    }
}
