import { aki } from "#common/api/client";

import { SlottedTemplateResult } from "#elements/types";

import { AdminStatus, AdminStatusCard } from "#admin/admin-overview/cards/AdminStatusCard";

import { P4Disposition } from "#styles/patternfly/constants";

import { AdminApi, SystemInfo } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { customElement, state } from "lit/decorators.js";

@customElement("ak-admin-fips-status-system")
export class FipsStatusCard extends AdminStatusCard<SystemInfo> {
    public override icon = "pf-icon pf-icon-server";
    public override label = msg("FIPS Status");

    @state()
    protected statusSummary: string = "";

    protected setStatus(summary: string, content: AdminStatus): Promise<AdminStatus> {
        this.statusSummary = summary;

        return Promise.resolve<AdminStatus>(content);
    }

    protected override getPrimaryValue(): Promise<SystemInfo> {
        return aki(AdminApi).adminSystemRetrieve();
    }

    protected override getStatus(value: SystemInfo): Promise<AdminStatus> {
        return value.runtime.opensslFipsEnabled
            ? this.setStatus(msg("OK"), {
                  icon: "fa fa-check-circle pf-m-success",
                  message: msg("FIPS compliance: passing"),
                  tone: P4Disposition.Success,
              })
            : this.setStatus(msg("Unverified"), {
                  icon: "fa fa-info-circle pf-m-warning",
                  message: msg("FIPS compliance: unverified"),
                  tone: P4Disposition.Warning,
              });
    }

    protected override renderValue(): SlottedTemplateResult {
        return this.statusSummary;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-fips-status-system": FipsStatusCard;
    }
}
