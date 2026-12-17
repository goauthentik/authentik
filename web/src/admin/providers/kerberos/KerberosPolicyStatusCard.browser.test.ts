import { KerberosPolicyStatusCard } from "#admin/providers/kerberos/KerberosPolicyStatusCard";

import {
    type KerberosPolicyStatus,
    KerberosPolicyStatusFromJSON,
    ProvidersApi,
} from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

const VERSION = "3f1c9a0b7d2e4f6a8b0c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a";
const OLD_VERSION = "aaaaaaaaaaaabbbbbbbbbbbbccccccccccccddddddddddddeeeeeeeeeeeeffff";
const COMPUTED_AT = "2026-12-17T10:00:00Z";

function instanceJSON(overrides: Record<string, unknown> = {}) {
    return {
        outpost: "0b6c1a52-0000-4000-8000-000000000001",
        outpost_name: "kerberos-outpost",
        uid: "instance-1",
        hostname: "kdc-1",
        last_seen: COMPUTED_AT,
        version: VERSION,
        computed_at: COMPUTED_AT,
        in_sync: true,
        stale: false,
        ...overrides,
    };
}

/** Build a status from the JSON the API sends, so dates are parsed as the client parses them. */
function statusFromAPI(overrides: Record<string, unknown> = {}): KerberosPolicyStatus {
    return KerberosPolicyStatusFromJSON({
        version: VERSION,
        computed_at: COMPUTED_AT,
        max_age: 1800,
        stale: false,
        errors: [],
        instances: [instanceJSON()],
        ...overrides,
    });
}

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

async function mount(status: KerberosPolicyStatus) {
    const retrieve = vi
        .spyOn(ProvidersApi.prototype, "providersKerberosPolicyStatusRetrieve")
        .mockResolvedValue(status);

    const card = new KerberosPolicyStatusCard();
    card.provider = { pk: 7 };
    document.body.append(card);

    await expect.poll(() => card.status).not.toBeNull();
    await card.updateComplete;

    return { card, retrieve };
}

const query = (card: KerberosPolicyStatusCard, testId: string) =>
    card.renderRoot.querySelector<HTMLElement>(`[data-test-id="${testId}"]`);

const queryAll = (card: KerberosPolicyStatusCard, testId: string) =>
    Array.from(card.renderRoot.querySelectorAll<HTMLElement>(`[data-test-id="${testId}"]`));

const text = (element: Element | null | undefined) =>
    element?.textContent?.replace(/\s+/g, " ").trim();

describe("Kerberos access policy card", () => {
    it("loads the status of the provider it's given", async () => {
        const { retrieve } = await mount(statusFromAPI());

        expect(retrieve).toHaveBeenCalledExactlyOnceWith({ id: 7 });
    });

    it("shows an empty state before the first compute", async () => {
        const { card } = await mount(
            statusFromAPI({
                version: null,
                computed_at: null,
                stale: true,
                instances: [
                    instanceJSON({ version: null, computed_at: null, in_sync: false, stale: true }),
                ],
            }),
        );

        expect(text(query(card, "kerberos-policy-empty"))).toContain("No decisions yet");
        expect(text(query(card, "kerberos-policy-empty"))).toContain("denies every ticket request");
        expect(card.renderRoot.querySelector("table")).toBeNull();
        expect(query(card, "kerberos-policy-badge")).toBeNull();
    });

    it("shows the short version and an in-sync instance", async () => {
        const { card } = await mount(statusFromAPI());

        const version = card.renderRoot.querySelector("dl code")!;
        expect(text(version)).toBe(VERSION.slice(0, 12));
        expect(version.getAttribute("title")).toBe(VERSION);
        expect(card.renderRoot.querySelector("dl ak-timestamp")).not.toBeNull();

        expect(text(query(card, "kerberos-policy-badge"))).toBe("Current");
        expect(query(card, "kerberos-policy-stale")).toBeNull();
        expect(query(card, "kerberos-policy-errors")).toBeNull();

        const [row] = queryAll(card, "kerberos-policy-instance");
        expect(text(row)).toContain("kerberos-outpost");
        expect(text(row)).toContain("kdc-1");
        expect(text(row)).toContain(VERSION.slice(0, 12));
        expect(text(query(card, "kerberos-instance-badge"))).toBe("In sync");
    });

    it("marks an instance that holds older, still valid decisions as behind", async () => {
        const { card } = await mount(
            statusFromAPI({
                instances: [instanceJSON({ version: OLD_VERSION, in_sync: false })],
            }),
        );

        expect(text(query(card, "kerberos-instance-badge"))).toBe("Behind");
    });

    it("warns when authentik's decisions and an instance's are stale", async () => {
        const { card } = await mount(
            statusFromAPI({
                stale: true,
                instances: [instanceJSON({ stale: true })],
            }),
        );

        expect(text(query(card, "kerberos-policy-badge"))).toBe("Stale");

        expect(text(query(card, "kerberos-policy-stale"))).toContain(
            "The KDC denies every ticket request",
        );

        // A stale instance denies everything, even when it holds the latest decisions
        expect(text(query(card, "kerberos-instance-badge"))).toBe("Stale: denies every ticket");
    });

    it("lists compute errors with the service they're about", async () => {
        const { card } = await mount(
            statusFromAPI({
                errors: [
                    { service: "nfs/nfs.example.com", message: "Policy engine failed" },
                    { service: null, message: "Some users were skipped" },
                ],
            }),
        );

        const errors = query(card, "kerberos-policy-errors")!;
        const items = Array.from(errors.querySelectorAll("li"), (li) => text(li));

        expect(items).toEqual([
            "nfs/nfs.example.com: Policy engine failed",
            "Some users were skipped",
        ]);

        expect(text(query(card, "kerberos-policy-badge"))).toBe("Current");
    });

    it("says so when no outpost instance has connected", async () => {
        const { card } = await mount(statusFromAPI({ instances: [] }));

        expect(card.renderRoot.querySelector("table")).toBeNull();
        expect(query(card, "kerberos-policy-no-instances")).not.toBeNull();
    });

    it("reloads when the page hands it a refreshed provider", async () => {
        const { card, retrieve } = await mount(statusFromAPI());

        retrieve.mockResolvedValue(statusFromAPI({ stale: true }));
        card.provider = { pk: 7 };

        await expect.poll(() => retrieve.mock.calls.length).toBe(2);
        await expect.poll(() => text(query(card, "kerberos-policy-badge"))).toBe("Stale");
    });

    it("shows an error when the status can't be loaded", async () => {
        vi.spyOn(ProvidersApi.prototype, "providersKerberosPolicyStatusRetrieve").mockRejectedValue(
            new Error("Network down"),
        );

        const card = new KerberosPolicyStatusCard();
        card.provider = { pk: 7 };
        document.body.append(card);

        await expect
            .poll(() => text(card.renderRoot.querySelector('[role="alert"]')))
            .toContain("Couldn't load the access policy status.");
    });
});
