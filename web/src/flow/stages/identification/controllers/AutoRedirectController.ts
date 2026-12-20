import { AKFlowUpdateChallengeRequest } from "#flow/events";
import { readReturningSignIn } from "#flow/sources/plex/storage";
import type { IdentificationHost } from "#flow/stages/identification/IdentificationStage";
import { multiTabClaimSignIn, multiTabCoordinationEnabled } from "#flow/tabs/orchestrator";

import { IdentificationChallenge } from "@goauthentik/api";
import { LoginSource } from "@goauthentik/api";

import { ReactiveController } from "lit";

/**
 * The source whose sign-in left for an external site and is now back.
 *
 * Source buttons swap in their stage client-side, so the server still has the
 * flow on identification. When the external site returns the browser to the
 * flow URL, this stage is what renders, and it has to hand the browser back to
 * the source that started the round trip.
 */
function findReturningSource(sources: LoginSource[]): LoginSource | null {
    // Only a page loaded through Plex's forwardUrl is a return. A pin left over
    // from a round trip that never came back must not take over the login page.
    const pending = readReturningSignIn();

    if (!pending) return null;

    return (
        sources.find(
            ({ challenge }) =>
                challenge.component === "ak-source-plex" && challenge.slug === pending.slug,
        ) ?? null
    );
}

/**
 * Handle automatic redirection when conditions require it
 *
 * @remarks
 *
 *   This controller contains business logic that triggers an automatic redirect to a different
 *   challenge before the host updates, if certain conditions from the first challenge are strictly
 *   met.
 *   With continuous login enabled, only one tab redirects at a time. The others stay on this stage
 *   until the redirecting tab signs in and resumes them, or until its sign-in goes stale.
 */
export class AutoRedirect implements ReactiveController {
    #claimedChallenge: IdentificationChallenge | null = null;
    #retryTimer = -1;

    constructor(private host: IdentificationHost) {}

    public hostDisconnected() {
        this.#clearRetryTimer();
        this.#claimedChallenge = null;
    }

    #clearRetryTimer() {
        window.clearTimeout(this.#retryTimer);
        this.#retryTimer = -1;
    }

    public hostUpdate() {
        const { challenge } = this.host;

        if (!challenge) {
            this.#clearRetryTimer();

            return;
        }

        const { userFields, passwordlessUrl, sources = [] } = challenge;

        const returningSource = findReturningSource(sources);

        if (returningSource) {
            this.host.dispatchEvent(new AKFlowUpdateChallengeRequest(returningSource.challenge));

            return;
        }

        // The rules for auto-redirect to a sole source:
        const onlyOneSource = sources.length === 1;
        const noUserAccessibleInputs = (userFields || []).length === 0;
        const noAlternativeMethods = !passwordlessUrl;

        if (!onlyOneSource || !noUserAccessibleInputs || !noAlternativeMethods) {
            this.#clearRetryTimer();

            return;
        }

        const redirect = () => {
            this.host.dispatchEvent(new AKFlowUpdateChallengeRequest(sources[0].challenge));
        };

        if (!multiTabCoordinationEnabled()) {
            redirect();

            return;
        }

        if (this.#claimedChallenge === challenge) {
            return;
        }

        this.#clearRetryTimer();
        this.#claimedChallenge = challenge;

        const claim = async () => {
            this.#retryTimer = -1;

            const wait = await multiTabClaimSignIn();

            if (!this.host.isConnected || this.host.challenge !== challenge) {
                return;
            }

            if (wait === 0) {
                redirect();

                return;
            }

            this.#retryTimer = window.setTimeout(claim, wait);
        };

        void claim();
    }
}

export default AutoRedirect;
