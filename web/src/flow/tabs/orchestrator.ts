import { globalAK } from "#common/global";
import type { PersistenceKey } from "#common/storage/shared";
import { ascii_letters, digits, randomString } from "#common/utils";

import { Broadcast } from "#flow/tabs/broadcast";
import { AKMultiTabExitEvent } from "#flow/tabs/events";
import { BroadcastMessage, BroadcastMessageType } from "#flow/tabs/messages";
import { TabID } from "#flow/tabs/TabID";

import { ConsoleLogger } from "#logger/browser";

/**
 * Multi-tab continuous-login coordination.
 *
 * When several tabs sit in the same flow (e.g. multiple SP-initiated SAML logins), only one needs
 * the user to authenticate. The tab that completes auth becomes the "leader" and walks every other
 * ("follower") tab through its own resume, one at a time:
 *
 * 1. The leader takes a cross-tab Web Lock ({@link TabLockName}) so a second finishing tab won't also
 *    start resuming — it suppresses its own exit and bows out. The lock is held for the duration of
 *    the resume loop and released automatically when the leader navigates away or is closed.
 * 2. For each discovered follower the leader mints a one-shot `resumeID`, starts waiting for that
 *    tab's exit, then tells it to continue ({@link Broadcast.resumeTab}).
 * 3. The follower stores the `resumeID`, re-enters its flow, and only echoes it back in an exit event
 *    once it reaches its OWN final redirect (see `final_redirect` / RedirectStage). The leader
 *    matches tabID + resumeID, so stale or out-of-order exits from earlier rounds are ignored.
 * 4. {@link waitForTabExit} bounds the wait so one stuck follower can't deadlock the leader.
 *
 * Resume is only ever started from a `final_redirect` challenge — the terminal redirect out of a
 * completed auth flow — never from intermediate hops (source stages, the same-origin SAML
 * re-entry).
 */

/**
 * Name of the cross-tab Web Lock that elects a single resume leader.
 */
const TabLockName = "ak:tab_locked" satisfies PersistenceKey;

/**
 * Name of the cross-tab Web Lock that elects a single tab to start a source sign-in.
 */
const SignInLockName = "ak:sign_in_locked" satisfies PersistenceKey;
const logger = ConsoleLogger.prefix("mtab/orchestrate");

// How often to poll for a follower that hasn't sent its exit event yet.
const TAB_EXIT_TIMEOUT_MS = 3000;
// Hard ceiling on waiting for a single follower, so one stuck tab can't block the leader forever.
const TAB_EXIT_MAX_WAIT_MS = 15000;
// Grace period after an exit event before resolving, to let the follower's navigation settle.
const TAB_EXIT_SETTLE_MS = 100;
// A final short discovery round when the initial response window found no followers.
const TAB_DISCOVERY_RETRY_MS = 250;

export function multiTabOrchestrateLeave() {
    Broadcast.shared.dispatchExit();
    TabID.shared.clear();
}

export function suppressNextExitForSameOriginNavigation() {
    Broadcast.shared.suppressNextExit();
}

export function allowNextExitForSameOriginNavigation() {
    Broadcast.shared.allowNextExit();
}

/**
 * Wait for a tab to exit, with a timeout and fallback to checking if the tab is still present.
 *
 * @param tabID The tab ID to wait for.
 * @param resumeID The resume ID to wait for.
 *
 * @returns A promise that resolves when the tab has exited or the timeout has been reached.
 */
function waitForTabExit(tabID: string, resumeID: string): Promise<void> {
    const { resolve, promise } = Promise.withResolvers<void>();
    const start = Date.now();

    let timeout = -1;
    let finished = false;
    const abort = new AbortController();

    const cleanup = (delay = 0) => {
        if (finished) {
            return;
        }

        finished = true;

        clearTimeout(timeout);
        abort.abort();

        setTimeout(() => {
            resolve();
        }, delay);
    };

    const exitListener = ({ tabID: eventTabID, resumeID: eventResumeID }: AKMultiTabExitEvent) => {
        if (eventTabID !== tabID || eventResumeID !== resumeID) {
            return;
        }

        logger.debug("tab exited", tabID);

        cleanup(TAB_EXIT_SETTLE_MS);
    };

    const timeoutCheck = async () => {
        if (Date.now() - start >= TAB_EXIT_MAX_WAIT_MS) {
            logger.warn("Timed out waiting for tab to complete, moving on", tabID);

            cleanup();

            return;
        }

        let tabs: Set<string>;

        try {
            tabs = await Broadcast.shared.discoverTabs();
        } catch (error: unknown) {
            // Nothing awaits this timer callback, so an error here would never resolve the wait
            // and would leave the leader stuck before its own redirect.
            logger.warn("Failed to check whether tab is still active, moving on", tabID, error);
            cleanup();

            return;
        }

        if (finished) {
            return;
        }

        if (!tabs.has(tabID)) {
            logger.warn("Timed out waiting for tab exit event, tab is gone", tabID);
            cleanup();

            return;
        }

        logger.warn("Timed out waiting for tab to exit, tab still active", tabID);

        timeout = setTimeout(timeoutCheck, TAB_EXIT_TIMEOUT_MS);
    };

    window.addEventListener(AKMultiTabExitEvent.eventName, exitListener, { signal: abort.signal });

    timeout = setTimeout(timeoutCheck, TAB_EXIT_TIMEOUT_MS);

    return promise;
}

export async function multiTabOrchestrateResume() {
    if (!multiTabCoordinationEnabled()) {
        return;
    }

    // `ifAvailable` returns immediately: a null lock means another tab already won leadership and
    // is driving the resume, so we bow out. The browser releases the lock for us when the leader
    // navigates away or is closed, so there is no stale lock to reap and no manual cleanup.
    await navigator.locks.request(TabLockName, { ifAvailable: true }, async (lock) => {
        if (!lock) {
            logger.debug("Tabs locked, suppressing same-origin exit.");
            suppressNextExitForSameOriginNavigation();

            return;
        }

        logger.debug("Acquired tab lock, orchestrating resume");

        const broadcast = Broadcast.shared;
        const tabs = new Set<string>();
        const discoveryDeadline = Date.now() + TAB_EXIT_MAX_WAIT_MS;
        const abort = new AbortController();

        // Capture replies even after the first discovery snapshot, while a follower is resuming.
        // This separate set is never cleared by the exit polling, and a tab is resumed only once.
        // Bound the time in which new followers may join so the leader can still redirect.
        broadcast.addEventListener(
            "message",
            (event: MessageEvent<BroadcastMessage>) => {
                if (
                    event.data.type === BroadcastMessageType.DiscoverReply &&
                    Date.now() < discoveryDeadline
                ) {
                    tabs.add(event.data.sender);
                }
            },
            { signal: abort.signal },
        );

        try {
            for (const tab of await broadcast.discoverTabs()) {
                tabs.add(tab);
            }

            // Even when the initial snapshot is empty, give slower tabs one bounded retry.
            if (tabs.size === 0) {
                for (const tab of await broadcast.discoverTabs(TAB_DISCOVERY_RETRY_MS)) {
                    tabs.add(tab);
                }
            }

            logger.debug("Got list of tabs", tabs);

            for (const tab of tabs) {
                const resumeID = randomString(32, ascii_letters + digits);
                const done = waitForTabExit(tab, resumeID);

                logger.debug("Telling tab to continue", tab);
                broadcast.resumeTab(tab, resumeID);

                await done;

                logger.debug("Tab done, continuing", tab);
            }
        } finally {
            abort.abort();
        }

        logger.debug("All tabs done.");
    });
}

/**
 * Whether tabs should coordinate their flows with each other.
 */
export function multiTabCoordinationEnabled(): boolean {
    return !!globalAK().brand.flags.flowsContinuousLogin && !!navigator.locks;
}

/**
 * Claim the source sign-in for this tab.
 *
 * Only one tab may leave for a source at a time, since the source only accepts the response to the
 * most recent request. The other tabs wait on the identification stage, and the tab that signs in
 * resumes them once it completes the flow. A sign-in that never completes, such as one whose tab
 * was closed, stops holding the other tabs after {@link Broadcast.SignInWaitMS}.
 *
 * @returns How long to wait before claiming again, or zero if this tab should start the sign-in.
 */
export async function multiTabClaimSignIn(): Promise<number> {
    if (!multiTabCoordinationEnabled()) {
        return 0;
    }

    // Coordinating across tabs is best-effort. Nothing it does may strand this tab on the
    // identification stage if locks or broadcast fail (e.g. in a restricted storage context).
    try {
        return await navigator.locks.request(SignInLockName, async () => {
            // Discovery also gives a pending announcement from the previous holder time to arrive.
            await Broadcast.shared.discoverTabs();

            const remaining = Broadcast.shared.signInWaitRemaining();

            if (remaining > 0) {
                logger.debug("Another tab is signing in, waiting for it", remaining);

                return remaining;
            }

            Broadcast.shared.announceSignIn();

            return 0;
        });
    } catch (error: unknown) {
        logger.warn("Failed to coordinate source sign-in across tabs, redirecting anyway", error);

        return 0;
    }
}
