import { aki } from "#common/api/client";
import { createPaginatedResponse } from "#common/api/responses";
import { plural } from "#common/ui/locale/plurals";

import { PaginatedResponse } from "#elements/table/Table";

import { StatusGroup, StatusRollupCard } from "#admin/admin-overview/cards/StatusRollupCard";

import { ProvidersApi, SourcesApi, SyncStatus, TaskAggregatedStatusEnum } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { customElement } from "lit/decorators.js";

type SyncState = "synced" | "syncing" | "overdue" | "failed";

/**
 * One kind of syncing integration: how to list its objects and fetch each one's sync status.
 */
interface SyncTarget<T> {
    label: string;
    list: () => Promise<PaginatedResponse<T>>;
    status: (element: T) => Promise<SyncStatus>;
}

@customElement("ak-admin-status-card-sync")
export class SyncStatusCard extends StatusRollupCard<SyncState> {
    public override icon = "fa fa-sync-alt";
    public override label = msg("Sync status");
    public override tooltip = msg("Integrations synced in the last 12 hours.");

    protected kinds = {
        synced: {
            label: msg("Synced", { id: "admin-overview.sync.legend.synced" }),
            color: "var(--pf-global--success-color--100)",
        },
        syncing: {
            label: msg("Syncing", { id: "admin-overview.sync.legend.syncing" }),
            color: "var(--pf-global--primary-color--100)",
        },
        overdue: {
            label: msg("Overdue", { id: "admin-overview.sync.legend.overdue" }),
            color: "var(--pf-global--warning-color--100)",
        },
        failed: {
            label: msg("Failed", { id: "admin-overview.sync.legend.failed" }),
            color: "var(--pf-global--danger-color--100)",
        },
    };

    protected override okKinds: SyncState[] = ["synced", "syncing"];
    protected override emptyMessage = msg("Nothing configured to sync.");

    protected override summary(total: number) {
        return msg(str`of ${total} synced on schedule`, { id: "admin-overview.sync.summary" });
    }

    protected async fetchStatus<T>({
        label,
        list,
        status,
    }: SyncTarget<T>): Promise<StatusGroup<SyncState>> {
        const objects = await list().catch(() => createPaginatedResponse<T>());

        const counts: Record<SyncState, number> = { synced: 0, syncing: 0, overdue: 0, failed: 0 };

        await Promise.all(
            objects.results.map(async (element) => {
                // Each source should have 3 successful tasks, so the worst task overwrites
                let state: SyncState = "synced";

                try {
                    const syncStatus = await status(element);

                    const now = new Date().getTime();
                    // 12 hours in milliseconds.
                    const maxDelta = 12 * 60 * 60 * 1000;

                    if (
                        syncStatus.lastSyncStatus === TaskAggregatedStatusEnum.Error ||
                        syncStatus.lastSyncStatus === TaskAggregatedStatusEnum.Rejected ||
                        syncStatus.lastSyncStatus === TaskAggregatedStatusEnum.Warning
                    ) {
                        state = "failed";
                    } else if (syncStatus.isRunning) {
                        state = "syncing";
                    } else if (
                        !syncStatus.lastSuccessfulSync ||
                        now - syncStatus.lastSuccessfulSync.getTime() > maxDelta
                    ) {
                        state = "overdue";
                    }
                } catch {
                    state = "overdue";
                }

                counts[state] += 1;
            }),
        );

        const total = objects.results.length;

        return {
            label,
            detail: plural(total, {
                one: () => msg("1 integration", { id: "admin-overview.sync.count.one" }),
                other: () =>
                    msg(str`${total} integrations`, { id: "admin-overview.sync.count.other" }),
            }),
            counts,
        };
    }

    protected override getPrimaryValue(): Promise<StatusGroup<SyncState>[]> {
        const providers = aki(ProvidersApi);
        const sources = aki(SourcesApi);

        return Promise.all([
            this.fetchStatus({
                label: msg("SCIM Provider"),
                list: () => providers.providersScimList(),
                status: ({ pk }) => providers.providersScimSyncStatusRetrieve({ id: pk }),
            }),
            this.fetchStatus({
                label: msg("Google Workspace Provider"),
                list: () => providers.providersGoogleWorkspaceList(),
                status: ({ pk }) =>
                    providers.providersGoogleWorkspaceSyncStatusRetrieve({ id: pk }),
            }),
            this.fetchStatus({
                label: msg("Microsoft Entra Provider"),
                list: () => providers.providersMicrosoftEntraList(),
                status: ({ pk }) => providers.providersMicrosoftEntraSyncStatusRetrieve({ id: pk }),
            }),
            this.fetchStatus({
                label: msg("LDAP Source"),
                list: () => sources.sourcesLdapList(),
                status: ({ slug }) => sources.sourcesLdapSyncStatusRetrieve({ slug }),
            }),
            this.fetchStatus({
                label: msg("Kerberos Source"),
                list: () => sources.sourcesKerberosList(),
                status: ({ slug }) => sources.sourcesKerberosSyncStatusRetrieve({ slug }),
            }),
        ]);
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-admin-status-card-sync": SyncStatusCard;
    }
}
