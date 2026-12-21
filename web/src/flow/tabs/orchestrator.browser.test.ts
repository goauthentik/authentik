import { injectBrand } from "#common/brand";

import { FlowMultitabController } from "#flow/controllers/FlowMultitabController";
import { Broadcast } from "#flow/tabs/broadcast";
import { AKMultiTabExitEvent } from "#flow/tabs/events";
import { BroadcastMessage, BroadcastMessageType } from "#flow/tabs/messages";
import { multiTabClaimSignIn, multiTabOrchestrateResume } from "#flow/tabs/orchestrator";
import { TabID } from "#flow/tabs/TabID";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const lockName = "ak:tab_locked";

// Longer than any follower wait, so these tests don't depend on the orchestrator's timeouts.
const EVENTUALLY_MS = 10 * 60_000;

/**
 * A broadcast that answers every discovery round with the given tab IDs, without a real channel.
 */
class RespondingBroadcast extends Broadcast {
    constructor(public replies: Set<string>) {
        super(`authentik-test-${crypto.randomUUID()}`);
    }

    protected override dispatchMessage(message: BroadcastMessage): void {
        if (message.type !== BroadcastMessageType.Discover) return;

        for (const tabID of this.replies) {
            this.discoveredTabIDs.add(tabID);
        }
    }
}

/**
 * Run `callback` with `broadcast` standing in for {@linkcode Broadcast.shared}.
 */
async function withSharedBroadcast(
    broadcast: Broadcast,
    callback: () => Promise<void>,
): Promise<void> {
    const shared = Broadcast.shared;

    Object.defineProperty(Broadcast, "shared", { configurable: true, value: broadcast });

    try {
        await callback();
    } finally {
        Object.defineProperty(Broadcast, "shared", { configurable: true, value: shared });

        broadcast[Symbol.dispose]();
        broadcast.close();
    }
}

beforeEach(() => {
    injectBrand({
        flags: {
            flowsContinuousLogin: true,
        },
    });
});

afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
});

describe("multiTabOrchestrateResume", () => {
    it.each([{ replies: [] }, { replies: ["fast"] }])(
        "resumes busy tabs once alongside discovery replies $replies",
        async ({ replies }) => {
            const broadcast = new RespondingBroadcast(new Set(replies));

            const resumeTab = vi.spyOn(broadcast, "resumeTab").mockImplementation((tab, id) => {
                window.dispatchEvent(new AKMultiTabExitEvent(tab, id));
            });

            const current = vi.spyOn(TabID.shared, "current", "get");

            const tabs = [TabID.shared.current, ...replies, "busy", "closed"].map((id) => {
                const tab = new FlowMultitabController(document.createElement("ak-flow-executor"));

                current.mockReturnValueOnce(id);
                tab.hostConnected();

                return tab;
            });

            tabs.pop()?.hostDisconnected();

            try {
                await withSharedBroadcast(broadcast, () => multiTabOrchestrateResume());

                expect(resumeTab.mock.calls.map(([tab]) => tab)).toEqual([...replies, "busy"]);
            } finally {
                for (const tab of tabs) tab.hostDisconnected();
            }
        },
    );

    it("bows out while another tab holds the lock", async () => {
        const broadcast = new RespondingBroadcast(new Set(["leader", "follower"]));
        const resumeTab = vi.spyOn(broadcast, "resumeTab");
        const suppressNextExit = vi.spyOn(broadcast, "suppressNextExit");

        await navigator.locks.request(lockName, () =>
            withSharedBroadcast(broadcast, () => multiTabOrchestrateResume()),
        );

        expect(resumeTab).not.toHaveBeenCalled();
        expect(suppressNextExit).toHaveBeenCalledOnce();
    });

    it("resumes a follower that never exits only once", async () => {
        vi.useFakeTimers();

        // A follower that answers every discovery round but never sends its exit event.
        const broadcast = new RespondingBroadcast(new Set(["follower"]));
        const resumeTab = vi.spyOn(broadcast, "resumeTab").mockImplementation(() => {});

        await withSharedBroadcast(broadcast, async () => {
            let settled = false;

            const orchestration = multiTabOrchestrateResume().then(() => {
                settled = true;
            });

            // The lock is granted asynchronously, so keep advancing until the leader is done.
            await vi.waitFor(async () => {
                await vi.advanceTimersByTimeAsync(EVENTUALLY_MS);

                expect(settled).toBe(true);
            });

            await orchestration;
        });

        expect(resumeTab).toHaveBeenCalledOnce();
    });
});

describe("multiTabClaimSignIn", () => {
    it("claims immediately and announces when no sign-in is pending", async () => {
        const broadcast = new RespondingBroadcast(new Set());
        const announceSignIn = vi.spyOn(broadcast, "announceSignIn");

        await withSharedBroadcast(broadcast, async () => {
            const wait = await multiTabClaimSignIn();

            expect(wait).toBe(0);
        });

        expect(announceSignIn).toHaveBeenCalledOnce();
    });

    it("waits while another sign-in is active, then claims once it goes stale", async () => {
        vi.useFakeTimers();

        const broadcast = new RespondingBroadcast(new Set());
        const announceSignIn = vi.spyOn(broadcast, "announceSignIn");

        // Record an active sign-in from another tab on this broadcast instance.
        broadcast.announceSignIn();
        announceSignIn.mockClear();

        await withSharedBroadcast(broadcast, async () => {
            let firstWait: number | undefined;

            const waitPromise = multiTabClaimSignIn().then((wait) => {
                firstWait = wait;
            });

            // The lock is granted asynchronously, so advance until discovery settles.
            await vi.waitFor(async () => {
                await vi.advanceTimersByTimeAsync(20);

                expect(firstWait).toBeDefined();
            });

            await waitPromise;

            expect(firstWait).toBeGreaterThan(0);
            expect(firstWait).toBeLessThanOrEqual(Broadcast.SignInWaitMS);
            expect(announceSignIn).not.toHaveBeenCalled();

            await vi.advanceTimersByTimeAsync(Broadcast.SignInWaitMS);

            let retryWait: number | undefined;

            const retryPromise = multiTabClaimSignIn().then((wait) => {
                retryWait = wait;
            });

            await vi.waitFor(async () => {
                await vi.advanceTimersByTimeAsync(20);

                expect(retryWait).toBeDefined();
            });

            await retryPromise;

            expect(retryWait).toBe(0);
        });

        expect(announceSignIn).toHaveBeenCalledOnce();
    });

    it("falls back to redirecting when navigator.locks.request rejects", async () => {
        const broadcast = new RespondingBroadcast(new Set());

        vi.spyOn(navigator.locks, "request").mockRejectedValue(
            new DOMException("Access is denied for this document.", "SecurityError"),
        );

        await withSharedBroadcast(broadcast, async () => {
            await expect(multiTabClaimSignIn()).resolves.toBe(0);
        });
    });
});
