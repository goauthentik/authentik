/**
 * Rules for the Application Summary
 *
 * Has no network or DOM dependencies, to keep it testable.
 */

import { CERTIFICATE_EXPIRY_WARNING_INTERVAL } from "#admin/constants";

import type {
    Application,
    CertificateKeyPair,
    Flow,
    Outpost,
    OutpostHealth,
    PolicyBinding,
} from "@goauthentik/api";

export type Loaded<T> =
    | { status: "ok"; value: T }
    | { status: "forbidden" } // What you get when an Admin can't view an application due to RBAC rules.
    | { status: "error"; error: unknown };

export type FlowRole = "authentication" | "authorization" | "invalidation";

export interface FlowSlot {
    role: FlowRole;
    uuid: string | null;
    flow: Flow | null;
}

export interface OutpostEntry {
    outpost: Outpost;
    health: OutpostHealth[];
}

export interface ApplicationSummaryData {
    bindings: Loaded<PolicyBinding[]>;
    flows: Loaded<FlowSlot[]> | null;
    brandAuthenticationFlow: Loaded<Flow | null> | null;
    certificates: Loaded<CertificateKeyPair[]> | null;
    outposts: Loaded<OutpostEntry[]> | null;
}

export type CertificateState = "expired" | "expiring" | "valid";

export function certificateState(expiry: Date, now: Date = new Date()): CertificateState {
    const remaining = expiry.getTime() - now.getTime();

    if (remaining <= 0) {
        return "expired";
    }

    return remaining <= CERTIFICATE_EXPIRY_WARNING_INTERVAL ? "expiring" : "valid";
}

export type Issue =
    | { id: "no-provider" }
    | { id: "no-outpost"; providerType: string }
    | { id: "outpost-offline"; outpost: Outpost }
    | { id: "cert-expired"; keypair: CertificateKeyPair; expiry: Date }
    | { id: "flow-unreadable"; role: FlowRole }
    | { id: "outpost-outdated"; outpost: Outpost; health: OutpostHealth }
    | { id: "cert-expiring"; keypair: CertificateKeyPair; expiry: Date }
    | { id: "all-bindings-disabled" }
    | { id: "some-outposts-offline"; offline: number; total: number };

export type IssueSeverity = "blocking" | "warning";

export const IssueSeverities: Record<Issue["id"], IssueSeverity> = {
    "no-provider": "blocking",
    "no-outpost": "blocking",
    "outpost-offline": "blocking",
    "cert-expired": "blocking",
    "flow-unreadable": "blocking",
    "outpost-outdated": "warning",
    "cert-expiring": "warning",
    "all-bindings-disabled": "warning",
    "some-outposts-offline": "warning",
};

export interface IssueReport {
    issues: Issue[];
    incomplete: boolean;
}

export const isBindingEnabled = (binding: PolicyBinding): boolean => binding.enabled !== false;

export function describeApplicationIssues(
    application: Application,
    data: ApplicationSummaryData,
    now: Date = new Date(),
): IssueReport {
    const issues: Issue[] = [];

    if (!application.provider) {
        issues.push({ id: "no-provider" });
    }

    const { outposts, certificates, flows, bindings } = data;

    if (outposts?.status === "ok") {
        const entries = outposts.value;
        const offline = entries.filter((entry) => entry.health.length === 0);

        if (entries.length === 0) {
            issues.push({
                id: "no-outpost",
                providerType: application.providerObj?.verboseName ?? "",
            });
        } else if (offline.length === entries.length) {
            issues.push({ id: "outpost-offline", outpost: entries[0].outpost });
        } else if (offline.length > 0) {
            issues.push({
                id: "some-outposts-offline",
                offline: offline.length,
                total: entries.length,
            });
        }

        for (const { outpost, health } of entries) {
            const outdated = health.find((h) => h.versionOutdated);

            if (outdated) {
                issues.push({ id: "outpost-outdated", outpost, health: outdated });
            }
        }
    }

    if (certificates?.status === "ok") {
        for (const keypair of certificates.value) {
            const expiry = keypair.certExpiry;

            if (!expiry) {
                continue;
            }

            const state = certificateState(expiry, now);

            if (state === "expired") {
                issues.push({ id: "cert-expired", keypair, expiry });
            }

            if (state === "expiring") {
                issues.push({ id: "cert-expiring", keypair, expiry });
            }
        }
    }

    if (flows?.status === "ok") {
        for (const slot of flows.value) {
            if (slot.uuid && !slot.flow) {
                issues.push({ id: "flow-unreadable", role: slot.role });
            }
        }
    }

    if (
        bindings.status === "ok" &&
        bindings.value.length > 0 &&
        !bindings.value.some(isBindingEnabled)
    ) {
        issues.push({ id: "all-bindings-disabled" });
    }

    const rank = (issue: Issue) => (IssueSeverities[issue.id] === "blocking" ? 0 : 1);

    issues.sort((a, b) => rank(a) - rank(b));

    const incomplete = Object.values(data).some(
        (step: Loaded<unknown> | null) => step !== null && step.status !== "ok",
    );

    return { issues, incomplete };
}
