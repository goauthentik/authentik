import { Broadcast } from "#flow/tabs/broadcast";
import {
    BroadcastMessage,
    BroadcastMessageDiscoverReply,
    BroadcastMessageType,
} from "#flow/tabs/messages";
import { TabID } from "#flow/tabs/TabID";

import { afterEach, describe, expect, it, vi } from "vitest";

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

afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
});

describe("Broadcast.discoverTabs", () => {
    it("includes a follower whose response takes longer than 20 ms", async () => {
        const channelName = `authentik-test-${crypto.randomUUID()}`;
        const leader = new Broadcast(channelName);
        const peer = new BroadcastChannel(channelName);

        let replyTimer: ReturnType<typeof setTimeout> | undefined;

        try {
            peer.addEventListener("message", (event: MessageEvent<BroadcastMessage>) => {
                if (event.data.type === BroadcastMessageType.Discover) {
                    replyTimer = setTimeout(() => {
                        peer.postMessage({
                            type: BroadcastMessageType.DiscoverReply,
                            sender: "busy-follower",
                            signInStartedAt: null,
                        } satisfies BroadcastMessage);
                    }, 75);
                }
            });

            expect(await leader.discoverTabs()).toContain("busy-follower");
        } finally {
            leader[Symbol.dispose]();
            leader.close();
            clearTimeout(replyTimer);
            peer.close();
        }
    });

    it("returns a snapshot that later discovery rounds don't change", async () => {
        const broadcast = new RespondingBroadcast(new Set(["follower"]));

        try {
            const first = await broadcast.discoverTabs();

            broadcast.replies.clear();

            const second = await broadcast.discoverTabs();

            expect([...first]).toEqual(["follower"]);
            expect(second.size).toBe(0);
        } finally {
            broadcast[Symbol.dispose]();
            broadcast.close();
        }
    });
});

describe("Broadcast sign-in state", () => {
    it("records its own sign-in so discovery replies advertise it while navigating away", async () => {
        const channelName = `authentik-test-${crypto.randomUUID()}`;
        const leader = new Broadcast(channelName);
        const peer = new BroadcastChannel(channelName);

        try {
            const replyPromise = new Promise<BroadcastMessageDiscoverReply>((resolve) => {
                peer.addEventListener("message", (event: MessageEvent<BroadcastMessage>) => {
                    if (event.data.type === BroadcastMessageType.DiscoverReply) {
                        resolve(event.data);
                    }
                });
            });

            leader.announceSignIn();

            expect(leader.signInWaitRemaining()).toBeGreaterThan(0);

            peer.postMessage({
                type: BroadcastMessageType.Discover,
                sender: "other-tab",
            } satisfies BroadcastMessage);

            const reply = await replyPromise;

            expect(reply.signInStartedAt).toEqual(expect.any(Number));
        } finally {
            leader[Symbol.dispose]();
            leader.close();
            peer.close();
        }
    });

    it("drops signInWaitRemaining to zero once Broadcast.SignInWaitMS elapses", () => {
        vi.useFakeTimers();

        const broadcast = new Broadcast(`authentik-test-${crypto.randomUUID()}`);

        try {
            broadcast.announceSignIn();

            expect(broadcast.signInWaitRemaining()).toBe(Broadcast.SignInWaitMS);

            vi.advanceTimersByTime(Broadcast.SignInWaitMS);

            expect(broadcast.signInWaitRemaining()).toBe(0);
        } finally {
            broadcast[Symbol.dispose]();
            broadcast.close();
        }
    });

    it("clears pending sign-in state when told to continue", async () => {
        const channelName = `authentik-test-${crypto.randomUUID()}`;

        const storageKey =
            `ak:test_resume_${crypto.randomUUID()}` as typeof Broadcast.SessionStorageKey;

        const waiting = new Broadcast(channelName, storageKey);
        const peer = new BroadcastChannel(channelName);

        try {
            peer.postMessage({
                type: BroadcastMessageType.SignInStarted,
                sender: "leader-tab",
                startedAt: Date.now(),
            } satisfies BroadcastMessage);

            await vi.waitFor(() => {
                expect(waiting.signInWaitRemaining()).toBeGreaterThan(0);
            });

            peer.postMessage({
                type: BroadcastMessageType.Continue,
                sender: "leader-tab",
                target: TabID.shared.current,
                resumeID: "resume-1",
            } satisfies BroadcastMessage);

            await vi.waitFor(() => {
                expect(waiting.signInWaitRemaining()).toBe(0);
            });
        } finally {
            sessionStorage.removeItem(storageKey);
            waiting[Symbol.dispose]();
            waiting.close();
            peer.close();
        }
    });
});
