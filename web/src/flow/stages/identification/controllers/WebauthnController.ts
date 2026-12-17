import {
    isConditionalMediationAvailable,
    isWebAuthnNotAllowedError,
    transformAssertionForServer,
    transformCredentialRequestOptions,
} from "#common/helpers/webauthn";

import { AKFlowSubmitRequest } from "#flow/events";
import type { IdentificationHost } from "#flow/stages/identification/IdentificationStage";

import { IdentificationChallenge } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { ReactiveController } from "lit";

type PasskeyChallenge = Omit<IdentificationChallenge, "passkeyChallenge"> & {
    passkeyChallenge?: PublicKeyCredentialRequestOptions;
};

/**
 * Determine if the user has conditional webauthn configured for their current device.
 *
 * @remarks
 *
 *   Conditional Webauthn is the mechanism where a device can store authentication details and
 *   request them automatically on the log-in page; if the user completes the browser-based
 *   transaction, their credentials are automatically and completely filled-in, allowing the user to
 *   proceed directly to the application. If enabled by site configuration, this controller queries
 *   the browser for Webauthn availability and, if present, requests a Webauthn transaction. (On
 *   most mobile devices this looks like the OS "pick an identity" and "use biometrics or your pin
 *   to unlock the credentials associated with that identity" dialogs.) This has no relationship to
 *   the fields presented by IdentificationStage; it is its own routine in filling the data
 *   structures otherwise filled by the IdentificationStage and submitting them to the server, so it
 *   needs only be added to the host stage and it works automatically. [conditional
 *   webauthn](https://developer.chrome.com/docs/identity/webauthn-conditional-ui)
 *   {@linkcode authenticate} asks for a passkey on demand, for a button next to the form. It uses
 *   the same challenge and the same submission as autofill; a cancelled prompt leaves the form as
 *   it was.
 */
export class WebauthnController implements ReactiveController {
    public passkey: PublicKeyCredentialRequestOptions | null = null;

    /**
     * Why the last on-demand passkey request failed. Not set when the user cancelled it.
     */
    public error: string | null = null;

    constructor(private host: IdentificationHost) {}

    #abortController: AbortController | null = null;

    //#endregion

    get #hostPasskey() {
        return (this.host.challenge as PasskeyChallenge)?.passkeyChallenge ?? null;
    }

    public get live() {
        return !!this.#hostPasskey;
    }

    /**
     * Whether the browser can ask for a passkey at all, e.g. not outside a secure context.
     */
    public get supported() {
        return typeof window.PublicKeyCredential !== "undefined";
    }

    /**
     * Ask for a passkey now, with the browser's own prompt, and submit it like an autofilled one.
     *
     * @remarks
     *
     *   Must be called from a click handler without awaiting anything first: Safari only shows the
     *   prompt while the click's user activation lasts. A pending conditional request is aborted
     *   first, as browsers allow one WebAuthn request at a time, and is restarted when the prompt
     *   is cancelled or fails, so autofill keeps working.
     */
    public authenticate(): void {
        const passkey = this.#hostPasskey;

        if (!passkey) return;

        this.#abortController?.abort();
        this.#abortController = new AbortController();
        const { signal } = this.#abortController;

        this.error = null;
        this.host.requestUpdate();

        navigator.credentials
            .get({ publicKey: transformCredentialRequestOptions(passkey), signal })
            .then((credential) => {
                if (!credential) return;

                this.host.dispatchEvent(
                    new AKFlowSubmitRequest(
                        { passkey: transformAssertionForServer(credential as PublicKeyCredential) },
                        { invisible: true },
                    ),
                );
            })
            .catch((error: unknown) => {
                // Aborted by a newer request or by leaving the stage.
                if (signal.aborted) return;

                if (!isWebAuthnNotAllowedError(error)) {
                    console.warn("authentik/identification: WebAuthn failed", error);

                    this.error = msg("Failed to authenticate");
                    this.host.requestUpdate();
                }

                this.#startConditionalWebAuthn(passkey);
            });
    }

    public hostUpdated() {
        // Only (re)start when the challenge changes; restarting on every re-render would abort
        // the pending request and the passkey autofill dropdown would never appear.
        if (this.passkey !== this.#hostPasskey) {
            this.passkey = this.#hostPasskey;

            if (this.passkey) {
                this.#startConditionalWebAuthn(this.passkey);
            }
        }
    }

    public hostDisconnected() {
        this.#abortController?.abort();
        this.#abortController = null;
    }

    /**
     * Start a conditional WebAuthn request for passkey autofill.
     * This allows users to select a passkey from the browser's autofill dropdown.
     */
    async #startConditionalWebAuthn(
        passkeyRequestOptions: PublicKeyCredentialRequestOptions,
    ): Promise<void> {
        // Check if browser supports conditional mediation
        const isAvailable = await isConditionalMediationAvailable();

        if (!isAvailable) {
            console.debug("authentik/identification: Conditional mediation not available");

            return;
        }

        // Abort any existing request
        this.#abortController?.abort();
        this.#abortController = new AbortController();
        const { signal } = this.#abortController;

        try {
            const publicKey = transformCredentialRequestOptions(passkeyRequestOptions);

            // Start the conditional WebAuthn request
            const credential = (await navigator.credentials.get({
                publicKey,
                mediation: "conditional",
                signal,
            })) as PublicKeyCredential | null;

            if (!credential) {
                console.debug("authentik/identification: No credential returned");

                return;
            }

            // Transform and submit the passkey response
            const passkey = transformAssertionForServer(credential);
            this.host.dispatchEvent(new AKFlowSubmitRequest({ passkey }, { invisible: true }));
        } catch (error) {
            if (error instanceof Error && error.name === "AbortError") {
                // Request was aborted, this is expected when navigating away
                console.debug("authentik/identification: Conditional WebAuthn aborted");

                return;
            }

            console.warn("authentik/identification: Conditional WebAuthn failed", error);
        }
    }
}

export default WebauthnController;
