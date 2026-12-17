import "#admin/providers/kerberos/KerberosPolicyStatusCard";
import "#admin/providers/kerberos/KerberosProviderForm";
import "#admin/providers/kerberos/KerberosServiceList";
import "#admin/rbac/ak-rbac-object-permission-page";
import "#admin/events/ObjectChangelog";
import "#elements/Alert";
import "#elements/Tabs";
import "#elements/forms/ModalForm";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFPage from "@patternfly/patternfly/components/Page/page.css";
import PFGallery from "@patternfly/patternfly/layouts/Gallery/gallery.css";
import PFDisplay from "@patternfly/patternfly/utilities/Display/display.css";
import PFSizing from "@patternfly/patternfly/utilities/Sizing/sizing.css";
import PFSpacing from "@patternfly/patternfly/utilities/Spacing/spacing.css";

import { aki } from "#common/api/client";
import { EVENT_REFRESH } from "#common/constants";

import { AKElement } from "#elements/Base";
import { SlottedTemplateResult } from "#elements/types";

import { KerberosProvider, ModelEnum, ProvidersApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { CSSResult, html, nothing, PropertyValues, TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { map } from "lit/directives/map.js";

function descriptionItem(term: string, description: unknown): TemplateResult {
    return html`<div class="pf-c-description-list__group">
        <dt class="pf-c-description-list__term">
            <span class="pf-c-description-list__text">${term}</span>
        </dt>
        <dd class="pf-c-description-list__description">
            <div class="pf-c-description-list__text">${description}</div>
        </dd>
    </div>`;
}

@customElement("ak-provider-kerberos-view")
export class KerberosProviderViewPage extends AKElement {
    @property({ type: Number })
    providerID?: number;

    @state()
    provider?: KerberosProvider;

    static styles: CSSResult[] = [
        PFButton,
        PFPage,
        PFDisplay,
        PFGallery,
        PFContent,
        PFCard,
        PFDescriptionList,
        PFList,
        PFSizing,
        PFSpacing,
    ];

    constructor() {
        super();

        this.addEventListener(EVENT_REFRESH, () => {
            if (!this.provider?.pk) return;
            // Setting providerID to the same value wouldn't trigger an update, so fetch directly.
            // The new provider object also makes the access policy card reload.
            this.fetchProvider(this.provider.pk);
        });
    }

    fetchProvider(id: number) {
        aki(ProvidersApi)
            .providersKerberosRetrieve({ id })
            .then((prov) => (this.provider = prov));
    }

    willUpdate(changedProperties: PropertyValues<this>) {
        if (changedProperties.has("providerID") && this.providerID) {
            this.fetchProvider(this.providerID);
        }
    }

    /**
     * How ticket decisions differ from application access. Shown above the services so admins
     * read it before binding anything.
     */
    renderServiceNotes(): SlottedTemplateResult {
        const example = `alice@${this.provider?.realm ?? "REALM"}`;

        return html`<ak-alert
            level="info"
            icon="fa-info-circle"
            data-test-id="kerberos-service-notes"
        >
            <p>
                ${msg(
                    "Bindings on a service decide which users may get Kerberos tickets for it. They don't work quite like application bindings:",
                    { id: "providers.kerberos.services.notes.title" },
                )}
            </p>
            <ul class="pf-c-list">
                <li>
                    ${msg(
                        "A service with no bindings denies everyone. Applications are the opposite: with no bindings, everyone may access them.",
                        { id: "providers.kerberos.services.notes.no-bindings" },
                    )}
                </li>
                <li>
                    ${msg(
                        "If a policy can't be evaluated, the ticket is denied, even when the binding's failure result is set to pass.",
                        { id: "providers.kerberos.services.notes.evaluation-error" },
                    )}
                </li>
                <li>
                    ${msg(
                        "Policies are evaluated ahead of time, without a request. Policies that need one, such as GeoIP, reputation, or checks on the HTTP request, deny.",
                        { id: "providers.kerberos.services.notes.request-context" },
                    )}
                </li>
                <li>
                    ${msg(
                        str`For now, a user's principal is their username and the realm, such as ${example}. This mapping is temporary and will change. Users whose username can't be a principal can't get tickets.`,
                        { id: "providers.kerberos.services.notes.temporary-mapping" },
                    )}
                </li>
                <li>
                    ${msg(
                        "Service principals have two or three components without the realm, such as nfs/host.example.com. A host that uses its own principal to get tickets, such as an NFS client's host/ principal, must also be registered here.",
                        { id: "providers.kerberos.services.notes.principals" },
                    )}
                </li>
            </ul>
        </ak-alert>`;
    }

    render(): SlottedTemplateResult {
        if (!this.provider) {
            return nothing;
        }

        return html`<main>
            <ak-tabs routed>
                <div
                    role="tabpanel"
                    tabindex="0"
                    slot="page-overview"
                    id="page-overview"
                    aria-label="${msg("Overview")}"
                    class="pf-c-page__main-section pf-m-no-padding-mobile"
                >
                    ${
                        this.provider.outpostSet.length < 1
                            ? html`<div slot="header" class="pf-c-banner pf-m-warning">
                                  ${msg("Warning: Provider is not used by any Outpost.")}
                              </div>`
                            : nothing
                    }
                    <div class="pf-u-display-flex pf-u-justify-content-center">
                        <div class="pf-u-w-75">
                            <div class="pf-c-card">
                                <div class="pf-c-card__body">
                                    <dl class="pf-c-description-list pf-m-3-col-on-lg">
                                        ${descriptionItem(msg("Name"), this.provider.name)}
                                        ${descriptionItem(
                                            msg("Realm", { id: "providers.kerberos.realm.label" }),
                                            html`<code>${this.provider.realm}</code>`,
                                        )}
                                        ${descriptionItem(
                                            msg("Maximum ticket lifetime", {
                                                id: "providers.kerberos.max-ticket-lifetime.label",
                                            }),
                                            this.provider.maxTicketLifetime,
                                        )}
                                        ${descriptionItem(
                                            msg("Maximum renewable lifetime", {
                                                id: "providers.kerberos.max-renewable-lifetime.label",
                                            }),
                                            this.provider.maxRenewableLifetime,
                                        )}
                                        ${descriptionItem(
                                            msg("Maximum decision age", {
                                                id: "providers.kerberos.policy-max-age.label",
                                            }),
                                            this.provider.policyMaxAge,
                                        )}
                                        ${descriptionItem(
                                            msg("Encryption types", {
                                                id: "providers.kerberos.enctypes.label",
                                            }),
                                            html`<ul>
                                                ${map(
                                                    this.provider.enctypes,
                                                    (enctype) =>
                                                        html`<li><code>${enctype}</code></li>`,
                                                )}
                                            </ul>`,
                                        )}
                                    </dl>
                                </div>
                                <div class="pf-c-card__footer">
                                    <ak-forms-modal>
                                        <span slot="submit">${msg("Save Changes")}</span>
                                        <span slot="header">
                                            ${msg("Update Kerberos Provider", {
                                                id: "providers.kerberos.update.header",
                                            })}
                                        </span>
                                        <ak-provider-kerberos-form
                                            slot="form"
                                            .instancePk=${this.provider.pk}
                                        >
                                        </ak-provider-kerberos-form>
                                        <button slot="trigger" class="pf-c-button pf-m-primary">
                                            ${msg("Edit")}
                                        </button>
                                    </ak-forms-modal>
                                </div>
                            </div>
                            <ak-provider-kerberos-policy-status
                                class="pf-u-mt-md"
                                .provider=${this.provider}
                            ></ak-provider-kerberos-policy-status>
                        </div>
                    </div>
                </div>
                <div
                    role="tabpanel"
                    tabindex="0"
                    slot="page-services"
                    id="page-services"
                    aria-label=${msg("Services", { id: "providers.kerberos.services.tab.label" })}
                    class="pf-c-page__main-section pf-m-no-padding-mobile"
                >
                    ${this.renderServiceNotes()}
                    <div class="pf-c-card pf-u-mt-md">
                        <ak-provider-kerberos-service-list
                            provider-pk=${this.provider.pk}
                            realm=${this.provider.realm}
                        ></ak-provider-kerberos-service-list>
                    </div>
                </div>
                <div
                    role="tabpanel"
                    tabindex="0"
                    slot="page-changelog"
                    id="page-changelog"
                    aria-label="${msg("Changelog")}"
                    class="pf-c-page__main-section pf-m-no-padding-mobile"
                >
                    <div class="pf-c-card">
                        <ak-object-changelog
                            targetModelPk=${this.provider.pk || ""}
                            targetModelName=${ModelEnum.AuthentikProvidersKerberosKerberosprovider}
                        >
                        </ak-object-changelog>
                    </div>
                </div>
                <ak-rbac-object-permission-page
                    role="tabpanel"
                    tabindex="0"
                    slot="page-permissions"
                    id="page-permissions"
                    aria-label="${msg("Permissions")}"
                    model=${ModelEnum.AuthentikProvidersKerberosKerberosprovider}
                    objectPk=${this.provider.pk}
                ></ak-rbac-object-permission-page>
            </ak-tabs>
        </main>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-kerberos-view": KerberosProviderViewPage;
    }
}
