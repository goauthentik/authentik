import "#elements/EmptyState";
import "#elements/Label";
import "#elements/timestamp/ak-timestamp";
import PFAlert from "@patternfly/patternfly/components/Alert/alert.css";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFTable from "@patternfly/patternfly/components/Table/table.css";

import { aki } from "#common/api/client";
import { parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";

import { AKElement } from "#elements/Base";
import { SlottedTemplateResult } from "#elements/types";

import {
    KerberosPolicyError,
    KerberosPolicyInstanceStatus,
    KerberosPolicyStatus,
    KerberosProvider,
    ProvidersApi,
} from "@goauthentik/api";

import { msg } from "@lit/localize";
import { css, CSSResult, html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { map } from "lit/directives/map.js";

/** The snapshot version is a sha256; this many hex digits identify it in the UI. */
export const SHORT_VERSION_LENGTH = 12;

export function shortVersion(version: string | null | undefined): string {
    return version ? version.slice(0, SHORT_VERSION_LENGTH) : "";
}

function renderVersion(version: string | null): SlottedTemplateResult {
    if (!version) {
        return msg("None", { id: "providers.kerberos.policy-status.version.none" });
    }

    return html`<code title=${version}>${shortVersion(version)}</code>`;
}

function renderTimestamp(timestamp: Date | null): SlottedTemplateResult {
    if (!timestamp) {
        return msg("Never", { id: "providers.kerberos.policy-status.computed-at.never" });
    }

    return html`<ak-timestamp .timestamp=${timestamp} datetime></ak-timestamp>`;
}

/**
 * The state of one outpost instance's decisions. Stale wins over in sync: an instance holding
 * the latest decisions still denies everything once they're too old.
 */
export function renderInstanceBadge(instance: KerberosPolicyInstanceStatus): SlottedTemplateResult {
    if (instance.stale) {
        return html`<ak-label status="danger" compact data-test-id="kerberos-instance-badge">
            ${msg("Stale: denies every ticket", {
                id: "providers.kerberos.policy-status.instance.stale",
            })}
        </ak-label>`;
    }

    if (instance.inSync) {
        return html`<ak-label status="success" compact data-test-id="kerberos-instance-badge">
            ${msg("In sync", { id: "providers.kerberos.policy-status.instance.in-sync" })}
        </ak-label>`;
    }

    return html`<ak-label status="warning" compact data-test-id="kerberos-instance-badge">
        ${msg("Behind", { id: "providers.kerberos.policy-status.instance.behind" })}
    </ak-label>`;
}

/**
 * Shows the ticket decisions authentik computed for a Kerberos realm, any errors computing
 * them, and which decisions each outpost instance holds.
 *
 * It loads the status whenever `provider` changes. The view page fetches a new provider object
 * on every refresh, so the status refreshes with the page.
 */
@customElement("ak-provider-kerberos-policy-status")
export class KerberosPolicyStatusCard extends AKElement {
    static styles: CSSResult[] = [
        PFAlert,
        PFButton,
        PFCard,
        PFDescriptionList,
        PFList,
        PFTable,
        css`
            .pf-c-card__header {
                align-items: center;
            }
            .pf-c-alert {
                margin-bottom: var(--pf-global--spacer--md);
            }
            .pf-c-description-list {
                margin-bottom: var(--pf-global--spacer--lg);
            }
        `,
    ];

    @property({ attribute: false })
    public provider: Pick<KerberosProvider, "pk"> | null = null;

    @state()
    public status: KerberosPolicyStatus | null = null;

    @state()
    protected error: string | null = null;

    @state()
    protected loading = false;

    #api = aki(ProvidersApi);

    /**
     * Load the status again. Resolves once it's rendered.
     */
    public async refresh(): Promise<void> {
        const id = this.provider?.pk;

        if (!id) return;

        this.loading = true;

        try {
            this.status = await this.#api.providersKerberosPolicyStatusRetrieve({
                id,
            });

            this.error = null;
        } catch (error) {
            const parsed = await parseAPIResponseError(error);
            this.error = pluckErrorDetail(parsed);
        } finally {
            this.loading = false;
        }

        await this.updateComplete;
    }

    protected override willUpdate(changed: PropertyValues<this>): void {
        if (changed.has("provider")) {
            this.refresh();
        }
    }

    protected renderStaleBadge(status: KerberosPolicyStatus): SlottedTemplateResult {
        if (status.stale) {
            return html`<ak-label status="danger" compact data-test-id="kerberos-policy-badge">
                ${msg("Stale", { id: "providers.kerberos.policy-status.stale.label" })}
            </ak-label>`;
        }

        return html`<ak-label status="success" compact data-test-id="kerberos-policy-badge">
            ${msg("Current", { id: "providers.kerberos.policy-status.current.label" })}
        </ak-label>`;
    }

    protected renderError(error: KerberosPolicyError): SlottedTemplateResult {
        if (!error.service) {
            return html`<li>${error.message}</li>`;
        }

        return html`<li><code>${error.service}</code>: ${error.message}</li>`;
    }

    protected renderErrors(status: KerberosPolicyStatus): SlottedTemplateResult {
        if (!status.errors.length) {
            return nothing;
        }

        return html`<div
            class="pf-c-alert pf-m-inline pf-m-danger"
            role="alert"
            data-test-id="kerberos-policy-errors"
        >
            <div class="pf-c-alert__icon">
                <i class="fas fa-fw fa-exclamation-circle" aria-hidden="true"></i>
            </div>
            <p class="pf-c-alert__title">
                ${msg("Some decisions couldn't be computed", {
                    id: "providers.kerberos.policy-status.errors.title",
                })}
            </p>
            <div class="pf-c-alert__description">
                <p>
                    ${msg(
                        "Nobody can get tickets for an affected service until the error is fixed.",
                        { id: "providers.kerberos.policy-status.errors.description" },
                    )}
                </p>
                <ul class="pf-c-list">
                    ${map(status.errors, (error) => this.renderError(error))}
                </ul>
            </div>
        </div>`;
    }

    protected renderStaleNotice(status: KerberosPolicyStatus): SlottedTemplateResult {
        if (!status.stale) {
            return nothing;
        }

        return html`<div
            class="pf-c-alert pf-m-inline pf-m-danger"
            role="alert"
            data-test-id="kerberos-policy-stale"
        >
            <div class="pf-c-alert__icon">
                <i class="fas fa-fw fa-exclamation-circle" aria-hidden="true"></i>
            </div>
            <p class="pf-c-alert__title">
                ${msg(
                    "authentik hasn't recomputed the decisions within the maximum decision age. The KDC denies every ticket request until it does.",
                    { id: "providers.kerberos.policy-status.stale.description" },
                )}
            </p>
        </div>`;
    }

    protected renderInstances(status: KerberosPolicyStatus): SlottedTemplateResult {
        if (!status.instances.length) {
            return html`<p data-test-id="kerberos-policy-no-instances">
                ${msg(
                    "No outpost instance has connected yet. Decisions reach the KDC through the outpost.",
                    { id: "providers.kerberos.policy-status.instances.empty" },
                )}
            </p>`;
        }

        return html`<table
            class="pf-c-table pf-m-compact pf-m-grid-md"
            role="grid"
            aria-label=${msg("Outpost instances", {
                id: "providers.kerberos.policy-status.instances.label",
            })}
        >
            <thead>
                <tr role="row">
                    <th role="columnheader" scope="col">
                        ${msg("Outpost", { id: "providers.kerberos.policy-status.column.outpost" })}
                    </th>
                    <th role="columnheader" scope="col">
                        ${msg("Hostname", {
                            id: "providers.kerberos.policy-status.column.hostname",
                        })}
                    </th>
                    <th role="columnheader" scope="col">
                        ${msg("Version held", {
                            id: "providers.kerberos.policy-status.column.version",
                        })}
                    </th>
                    <th role="columnheader" scope="col">
                        ${msg("Computed", {
                            id: "providers.kerberos.policy-status.column.computed-at",
                        })}
                    </th>
                    <th role="columnheader" scope="col">
                        ${msg("Status", { id: "providers.kerberos.policy-status.column.status" })}
                    </th>
                </tr>
            </thead>
            <tbody role="rowgroup">
                ${map(
                    status.instances,
                    (instance) =>
                        html`<tr role="row" data-test-id="kerberos-policy-instance">
                            <td role="cell">${instance.outpostName}</td>
                            <td role="cell">${instance.hostname}</td>
                            <td role="cell">${renderVersion(instance.version)}</td>
                            <td role="cell">${renderTimestamp(instance.computedAt)}</td>
                            <td role="cell">${renderInstanceBadge(instance)}</td>
                        </tr>`,
                )}
            </tbody>
        </table>`;
    }

    protected renderStatus(status: KerberosPolicyStatus): SlottedTemplateResult {
        if (!status.version) {
            return html`<ak-empty-state
                icon="fa-hourglass-half"
                data-test-id="kerberos-policy-empty"
            >
                <span
                    >${msg("No decisions yet", {
                        id: "providers.kerberos.policy-status.empty.label",
                    })}</span
                >
                <div slot="body">
                    ${msg(
                        "authentik hasn't computed who may get tickets for this realm yet. Until it does, the KDC denies every ticket request. Decisions are computed shortly after the provider or its services change, and every few minutes.",
                        { id: "providers.kerberos.policy-status.empty.description" },
                    )}
                </div>
            </ak-empty-state>`;
        }

        return html`${this.renderStaleNotice(status)} ${this.renderErrors(status)}
            <dl class="pf-c-description-list pf-m-horizontal pf-m-compact">
                <div class="pf-c-description-list__group">
                    <dt class="pf-c-description-list__term">
                        <span class="pf-c-description-list__text"
                            >${msg("Version", {
                                id: "providers.kerberos.policy-status.version.label",
                            })}</span
                        >
                    </dt>
                    <dd class="pf-c-description-list__description">
                        <div class="pf-c-description-list__text">
                            ${renderVersion(status.version)} ${this.renderStaleBadge(status)}
                        </div>
                    </dd>
                </div>
                <div class="pf-c-description-list__group">
                    <dt class="pf-c-description-list__term">
                        <span class="pf-c-description-list__text"
                            >${msg("Computed", {
                                id: "providers.kerberos.policy-status.computed-at.label",
                            })}</span
                        >
                    </dt>
                    <dd class="pf-c-description-list__description">
                        <div class="pf-c-description-list__text">
                            ${renderTimestamp(status.computedAt)}
                        </div>
                    </dd>
                </div>
            </dl>
            ${this.renderInstances(status)}`;
    }

    protected renderBody(): SlottedTemplateResult {
        if (this.error) {
            return html`<div class="pf-c-alert pf-m-inline pf-m-danger" role="alert">
                <div class="pf-c-alert__icon">
                    <i class="fas fa-fw fa-exclamation-circle" aria-hidden="true"></i>
                </div>
                <p class="pf-c-alert__title">
                    ${msg("Couldn't load the access policy status.", {
                        id: "providers.kerberos.policy-status.load.error",
                    })}
                </p>
                <div class="pf-c-alert__description"><p>${this.error}</p></div>
            </div>`;
        }

        if (!this.status) {
            return html`<ak-empty-state loading></ak-empty-state>`;
        }

        return this.renderStatus(this.status);
    }

    protected override render(): SlottedTemplateResult {
        return html`<div class="pf-c-card">
            <div class="pf-c-card__header">
                <div class="pf-c-card__title">
                    ${msg("Access policy", { id: "providers.kerberos.policy-status.title" })}
                </div>
                <div class="pf-c-card__actions">
                    <button
                        type="button"
                        class="pf-c-button pf-m-plain"
                        aria-label=${msg("Refresh", {
                            id: "providers.kerberos.policy-status.refresh.label",
                        })}
                        ?disabled=${this.loading}
                        @click=${() => this.refresh()}
                    >
                        <i class="fas fa-sync-alt" aria-hidden="true"></i>
                    </button>
                </div>
            </div>
            <div class="pf-c-card__body">
                <p class="pf-c-card__body-description">
                    ${msg(
                        "authentik decides who may get tickets and sends the decisions to the outpost, which the KDC asks for every ticket request.",
                        { id: "providers.kerberos.policy-status.description" },
                    )}
                </p>
            </div>
            <div class="pf-c-card__body">${this.renderBody()}</div>
        </div>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-kerberos-policy-status": KerberosPolicyStatusCard;
    }
}
