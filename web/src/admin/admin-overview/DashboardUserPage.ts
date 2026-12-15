import "#admin/admin-overview/charts/AdminModelPerDay";
import "#elements/cards/AggregateCard";
import "#elements/ak-divider";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFList from "@patternfly/patternfly/components/List/list.css";
import PFPage from "@patternfly/patternfly/components/Page/page.css";
import PFGrid from "@patternfly/patternfly/layouts/Grid/grid.css";

import { AKElement } from "#elements/Base";
import { setPageDetails } from "#elements/router/meta";
import { SlottedTemplateResult } from "#elements/types";

import Styles from "#admin/admin-overview/DashboardUserPage.css";

import { EventActions, EventsEventsVolumeListRequest } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { CSSResult, html, PropertyValues } from "lit";
import { customElement } from "lit/decorators.js";

const userVolumeListRequest: EventsEventsVolumeListRequest = {
    contextModelApp: "authentik_core",
    contextModelName: "user",
};

@customElement("ak-admin-dashboard-users")
export class DashboardUserPage extends AKElement {
    public static styles: CSSResult[] = [
        // ---
        PFGrid,
        PFPage,
        PFContent,
        PFList,
        Styles,
    ];

    protected override render(): SlottedTemplateResult {
        return html`<section class="pf-c-page__main-section">
            <div class="pf-l-grid pf-m-gutter">
                <div
                    class="pf-l-grid__item pf-m-12-col pf-m-12-col-on-xl pf-m-12-col-on-2xl hero-chart-container"
                >
                    <ak-aggregate-card label=${msg("Users created per day in the last month")}>
                        <ak-charts-admin-model-per-day
                            .query=${userVolumeListRequest}
                            label=${msg("Users created")}
                        >
                        </ak-charts-admin-model-per-day>
                    </ak-aggregate-card>
                </div>
                <div class="pf-l-grid__item pf-m-12-col">
                    <ak-divider></ak-divider>
                </div>
                <!-- row 2 -->
                <div
                    class="pf-l-grid__item pf-m-12-col pf-m-6-col-on-xl pf-m-6-col-on-2xl hero-chart-container"
                >
                    <ak-aggregate-card
                        label=${msg("Sign-ins per day in the last month", { id: "auth.metrics.sign-ins-per-day.label", desc: "Dashboard card title charting daily sign-ins over the last month." })}
                    >
                        <ak-charts-admin-model-per-day
                            action=${EventActions.Login}
                            label=${msg("Sign-ins", { id: "auth.metrics.sign-ins.label", desc: "Column or legend label counting successful user sign-ins." })}
                        >
                        </ak-charts-admin-model-per-day>
                    </ak-aggregate-card>
                </div>
                <div
                    class="pf-l-grid__item pf-m-12-col pf-m-6-col-on-xl pf-m-6-col-on-2xl hero-chart-container"
                >
                    <ak-aggregate-card
                        label=${msg("Failed sign-ins per day in the last month", { id: "auth.metrics.sign-ins-failed-per-day.label", desc: "Dashboard card title charting daily failed sign-ins over the last month." })}
                    >
                        <ak-charts-admin-model-per-day
                            action=${EventActions.LoginFailed}
                            label=${msg("Failed sign-ins", { id: "auth.metrics.sign-ins-failed.label", desc: "Chart series label for failed user sign-in attempts." })}
                        >
                        </ak-charts-admin-model-per-day>
                    </ak-aggregate-card>
                </div>
            </div>
        </section>`;
    }

    protected override updated(changed: PropertyValues<this>): void {
        super.updated(changed);

        setPageDetails({
            icon: "pf-icon pf-icon-user",
            header: msg("User Statistics"),
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-dashboard-users": DashboardUserPage;
    }
}
