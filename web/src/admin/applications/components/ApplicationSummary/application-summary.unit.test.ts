import {
    ApplicationSummaryData,
    certificateState,
    describeApplicationIssues,
    Loaded,
    OutpostEntry,
} from "#admin/applications/components/ApplicationSummary/application-summary";

import {
    type Application,
    type CertificateKeyPair,
    type Outpost,
    type OutpostHealth,
    type PolicyBinding,
} from "@goauthentik/api";

import { describe, expect, it } from "vitest";

const NOW = new Date("2027-01-15T12:00:00Z");
const DAY = 24 * 60 * 60 * 1000;

const ok = <T>(value: T): Loaded<T> => ({ status: "ok", value });

function makeApplication(overrides: Partial<Application> = {}): Application {
    return {
        slug: "grafana",
        provider: 1,
        providerObj: { verboseName: "Proxy Provider" },
        ...overrides,
    } as Application;
}

function makeData(overrides: Partial<ApplicationSummaryData> = {}): ApplicationSummaryData {
    return {
        bindings: ok([]),
        flows: null,
        brandAuthenticationFlow: null,
        certificates: null,
        outposts: null,
        ...overrides,
    };
}

const makeKeypair = (name: string, expiresInDays: number | null) =>
    ({
        pk: name,
        name,
        certExpiry: expiresInDays === null ? null : new Date(NOW.getTime() + expiresInDays * DAY),
    }) as CertificateKeyPair;

const makeOutpost = (pk: string, health: Partial<OutpostHealth>[] = [{}]): OutpostEntry => ({
    outpost: { pk, name: pk } as Outpost,
    health: health as OutpostHealth[],
});

const ids = (application: Application, data: ApplicationSummaryData) =>
    describeApplicationIssues(application, data, NOW).issues.map((issue) => issue.id);

describe("describeApplicationIssues", () => {
    it("returns no issues for a healthy application", () => {
        expect(ids(makeApplication(), makeData())).toEqual([]);
    });

    it("reports no-provider when the application has no provider", () => {
        expect(ids(makeApplication({ provider: null, providerObj: null }), makeData())).toEqual([
            "no-provider",
        ]);
    });

    it("reports no-outpost when an outpost-backed provider has no outposts", () => {
        const report = describeApplicationIssues(
            makeApplication(),
            makeData({ outposts: ok([]) }),
            NOW,
        );

        expect(report.issues).toEqual([{ id: "no-outpost", providerType: "Proxy Provider" }]);
    });

    it("reports outpost-offline when no outpost has reported health", () => {
        const data = makeData({ outposts: ok([makeOutpost("a", []), makeOutpost("b", [])]) });

        expect(ids(makeApplication(), data)).toEqual(["outpost-offline"]);
    });

    it("reports some-outposts-offline when only some outposts have reported health", () => {
        const data = makeData({ outposts: ok([makeOutpost("a", []), makeOutpost("b")]) });
        const report = describeApplicationIssues(makeApplication(), data, NOW);

        expect(report.issues).toEqual([{ id: "some-outposts-offline", offline: 1, total: 2 }]);
    });

    it("reports outpost-outdated once per outdated outpost", () => {
        const data = makeData({
            outposts: ok([
                makeOutpost("a", [{ versionOutdated: true }, { versionOutdated: true }]),
                makeOutpost("b", [{ versionOutdated: false }]),
            ]),
        });

        expect(ids(makeApplication(), data)).toEqual(["outpost-outdated"]);
    });

    it("reports cert-expired for a certificate past its expiry", () => {
        const data = makeData({ certificates: ok([makeKeypair("tls", -3)]) });

        expect(ids(makeApplication(), data)).toEqual(["cert-expired"]);
    });

    it("reports cert-expiring for a certificate within the warning window", () => {
        const data = makeData({ certificates: ok([makeKeypair("tls", 30)]) });

        expect(ids(makeApplication(), data)).toEqual(["cert-expiring"]);
    });

    it("ignores certificates beyond the warning window or without an expiry", () => {
        const data = makeData({
            certificates: ok([makeKeypair("later", 31), makeKeypair("unknown", null)]),
        });

        expect(ids(makeApplication(), data)).toEqual([]);
    });

    it("reports flow-unreadable when a flow reference resolves to nothing", () => {
        const data = makeData({
            flows: ok([
                { role: "authentication", uuid: null, flow: null },
                { role: "authorization", uuid: "missing", flow: null },
            ]),
        });

        const report = describeApplicationIssues(makeApplication(), data, NOW);

        expect(report.issues).toEqual([{ id: "flow-unreadable", role: "authorization" }]);
    });

    it("reports all-bindings-disabled when every binding is disabled", () => {
        const data = makeData({
            bindings: ok([{ enabled: false }, { enabled: false }] as PolicyBinding[]),
        });

        expect(ids(makeApplication(), data)).toEqual(["all-bindings-disabled"]);
    });

    it("treats a binding without an enabled flag as enabled", () => {
        const data = makeData({ bindings: ok([{ enabled: false }, {}] as PolicyBinding[]) });

        expect(ids(makeApplication(), data)).toEqual([]);
    });

    it("orders blocking issues before warnings", () => {
        const data = makeData({
            bindings: ok([{ enabled: false }] as PolicyBinding[]),
            certificates: ok([makeKeypair("soon", 5), makeKeypair("gone", -1)]),
        });

        expect(ids(makeApplication(), data)).toEqual([
            "cert-expired",
            "cert-expiring",
            "all-bindings-disabled",
        ]);
    });

    it("skips the rules of a step that failed to load", () => {
        const data = makeData({ outposts: { status: "forbidden" } });

        expect(ids(makeApplication(), data)).toEqual([]);
    });

    it("flags the report as incomplete when a step failed to load", () => {
        const data = makeData({ certificates: { status: "error", error: new Error("boom") } });

        expect(describeApplicationIssues(makeApplication(), data, NOW).incomplete).toBe(true);
    });

    it("does not flag the report as incomplete when skipped steps are null", () => {
        expect(describeApplicationIssues(makeApplication(), makeData(), NOW).incomplete).toBe(
            false,
        );
    });
});

describe("certificateState", () => {
    it("returns expired at the exact expiry instant", () => {
        expect(certificateState(NOW, NOW)).toBe("expired");
    });

    it("returns expiring at exactly thirty days out", () => {
        expect(certificateState(new Date(NOW.getTime() + 30 * DAY), NOW)).toBe("expiring");
    });

    it("returns valid just past thirty days out", () => {
        expect(certificateState(new Date(NOW.getTime() + 30 * DAY + 1), NOW)).toBe("valid");
    });
});
