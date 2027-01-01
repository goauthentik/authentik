import { aki } from "#common/api/client";

import { SlottedTemplateResult } from "#elements/types";

import { AdminStatus, AdminStatusCard } from "#admin/admin-overview/cards/AdminStatusCard";

import { P4Disposition } from "#styles/patternfly/constants";

import { TasksApi, Worker } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { customElement } from "lit/decorators.js";

@customElement("ak-admin-status-card-workers")
export class WorkersStatusCard extends AdminStatusCard<Worker[]> {
    public override icon = "pf-icon pf-icon-server";
    public override label = msg("Workers");

    protected override async getPrimaryValue(): Promise<Worker[]> {
        return aki(TasksApi).tasksWorkersList();
    }

    protected override async getStatus(value: Worker[]): Promise<AdminStatus> {
        if (!value.length) {
            return Promise.resolve<AdminStatus>({
                icon: "fa fa-times-circle pf-m-danger",
                message: msg("No workers connected. Background tasks will not run."),
                tone: P4Disposition.Danger,
            });
        }

        if (value.some((w) => !w.versionMatching)) {
            return Promise.resolve<AdminStatus>({
                icon: "fa fa-times-circle pf-m-danger",
                message: msg("Worker with incorrect version connected."),
                tone: P4Disposition.Danger,
            });
        }

        return Promise.resolve<AdminStatus>({
            icon: "fa fa-check-circle pf-m-success",
            tone: P4Disposition.Success,
        });
    }

    protected override renderValue(): SlottedTemplateResult {
        return this.value?.length ?? null;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-status-card-workers": WorkersStatusCard;
    }
}
