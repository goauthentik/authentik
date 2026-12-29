import "#admin/admin-overview/cards/TopApplicationsTable";
import "#admin/admin-overview/cards/AdminStatusCard";
import "#admin/admin-overview/cards/FipsStatusCard";
import "#admin/components/ak-event-history";
import "#admin/admin-overview/cards/EventTimelineCard";
import "#admin/admin-overview/cards/SystemStatusCard";
import "#admin/admin-overview/cards/VersionStatusCard";
import "#admin/admin-overview/cards/WorkerStatusCard";
import "#admin/admin-overview/charts/AdminLoginAuthorizeChart";
import "#admin/admin-overview/cards/OutpostStatusCard";
import "#admin/admin-overview/cards/SyncStatusCard";
import "#elements/cards/AggregateCard";
import "#elements/cards/QuickActionsCard";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFPage from "@patternfly/patternfly/components/Page/page.css";

import { formatUserDisplayName } from "#common/users";

import { AKElement } from "#elements/Base";
import type { QuickAction } from "#elements/cards/QuickActionsCard";
import { WithLicenseSummary } from "#elements/mixins/license";
import { WithSession } from "#elements/mixins/session";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { setPageDetails } from "#elements/router/meta";
import { SlottedTemplateResult } from "#elements/types";

import Styles from "#admin/admin-overview/AdminOverviewPage.css";

import { msg, str } from "@lit/localize";
import { CSSResult, html, PropertyValues } from "lit";
import { customElement } from "lit/decorators.js";

const AdminOverviewBase = WithLicenseSummary(WithSession(AKElement));

@customElement("ak-admin-overview")
export class AdminOverviewPage extends AdminOverviewBase {
    public static styles: CSSResult[] = [
        // ---
        PFPage,
        PFContent,
        Styles,
    ];

    protected quickActions: QuickAction[] = [
        [
            msg("Create a new application"),
            toAdminInterface("core/applications", { "create-wizard": "application" }),
        ],
        [msg("Check the logs"), toAdminInterface("events/log")],
        [msg("Explore integrations"), "https://integrations.goauthentik.io/", true],
        [msg("Manage users"), toAdminInterface("identity/users")],
        [msg("Check the release notes"), import.meta.env.AK_DOCS_RELEASE_NOTES_URL, true],
    ];

    protected override render(): SlottedTemplateResult {
        return html` <main class="pf-c-page__main-section" aria-label=${msg("Overview")}>
            <div class="page-rows">
                <div class="primary-row">
                    <div class="chart-column">
                        <div class="status-cards">${this.renderCards()}</div>
                        <ak-charts-admin-login-authorization></ak-charts-admin-login-authorization>
                    </div>
                    <div class="events-column chart-container">
                        <ak-event-timeline-card></ak-event-timeline-card>
                    </div>
                </div>
                <div class="secondary-row">
                    <ak-quick-actions-card
                        name="quick-actions"
                        .actions=${this.quickActions}
                    ></ak-quick-actions-card>
                    <ak-admin-status-card-outpost name="outposts"></ak-admin-status-card-outpost>
                    <ak-admin-status-card-sync name="sync-status"></ak-admin-status-card-sync>
                    <div name="top-applications" class="chart-container">
                        <ak-top-applications-table></ak-top-applications-table>
                    </div>
                </div>
            </div>
        </main>`;
    }

    protected renderCards(): SlottedTemplateResult {
        return html`<ak-admin-status-system name="system-status"></ak-admin-status-system>
            <ak-admin-status-version name="version-status"></ak-admin-status-version>
            <ak-admin-status-card-workers name="worker-status"></ak-admin-status-card-workers>
            ${
                this.hasEnterpriseLicense
                    ? html`<ak-admin-fips-status-system
                          name="fips-status"
                      ></ak-admin-fips-status-system>`
                    : null
            }`;
    }

    protected override updated(changed: PropertyValues<this>): void {
        super.updated(changed);
        const displayName = formatUserDisplayName(this.currentUser);

        setPageDetails({
            header: displayName ? msg(str`Welcome, ${displayName}`) : msg("Welcome"),
            description: msg("General system status"),
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-overview": AdminOverviewPage;
    }
}
