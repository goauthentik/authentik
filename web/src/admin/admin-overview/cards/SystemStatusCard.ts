import { aki } from "#common/api/client";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { SlottedTemplateResult } from "#elements/types";

import { AdminStatus, AdminStatusCard } from "#admin/admin-overview/cards/AdminStatusCard";

import { P4Disposition } from "#styles/patternfly/constants";

import { AdminApi, SystemInfo } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-admin-status-system")
export class SystemStatusCard extends AdminStatusCard<SystemInfo> {
    now?: Date;

    public override icon = "pf-icon pf-icon-server";
    public override label = msg("Status");

    @state()
    protected statusSummary?: string;

    protected override getPrimaryValue(): Promise<SystemInfo> {
        this.now = new Date();

        return aki(AdminApi).adminSystemRetrieve();
    }

    protected override getStatus(value: SystemInfo): Promise<AdminStatus> {
        if (!value.embeddedOutpostDisabled && value.embeddedOutpostHost === "") {
            this.statusSummary = msg("Warning");

            return Promise.resolve<AdminStatus>({
                icon: "fa fa-exclamation-triangle pf-m-warning",
                message: html`${msg("Embedded outpost is not configured correctly.")}
                    <a href=${toAdminInterface("outpost/outposts")}>${msg("Check outposts.")}</a>`,
                tone: P4Disposition.Warning,
            });
        }

        if (!value.httpIsSecure && document.location.protocol === "https:") {
            this.statusSummary = msg("Warning");

            return Promise.resolve<AdminStatus>({
                icon: "fa fa-exclamation-triangle pf-m-warning",
                message: msg("HTTPS is not detected correctly"),
                tone: P4Disposition.Warning,
            });
        }

        const timeDiff = value.serverTime.getTime() - (this.now || new Date()).getTime();

        if (timeDiff > 5000 || timeDiff < -5000) {
            this.statusSummary = msg("Warning");

            return Promise.resolve<AdminStatus>({
                icon: "fa fa-exclamation-triangle pf-m-warning",
                message: msg("Server and client are further than 5 seconds apart."),
                tone: P4Disposition.Warning,
            });
        }

        this.statusSummary = msg("OK");

        return Promise.resolve<AdminStatus>({
            icon: "fa fa-check-circle pf-m-success",
            message: msg("Everything is ok."),
            tone: P4Disposition.Success,
        });
    }

    protected override renderValue(): SlottedTemplateResult {
        return this.statusSummary ?? null;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-status-system": SystemStatusCard;
    }
}
