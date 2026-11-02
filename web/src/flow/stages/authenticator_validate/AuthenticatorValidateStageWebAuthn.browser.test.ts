import "#flow/stages/authenticator_validate/AuthenticatorValidateStageWebAuthn";
import "#flow/stages/authenticator_validate/AuthenticatorValidateStage";
import { StageHost } from "#flow/types";

import {
    AuthenticatorValidationChallenge,
    DeviceChallenge,
    DeviceClassesEnum,
    FlowsApi,
} from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const deviceChallenge: DeviceChallenge = {
    deviceClass: DeviceClassesEnum.Webauthn,
    deviceUid: "1",
    challenge: { challenge: "AA==" },
    lastUsed: new Date(),
};

function challengeOf(
    overrides: Partial<AuthenticatorValidationChallenge> = {},
): AuthenticatorValidationChallenge {
    return {
        component: "ak-stage-authenticator-validate",
        pendingUser: "akadmin",
        pendingUserAvatar: "",
        deviceChallenges: [deviceChallenge],
        configurationStages: [],
        ...overrides,
    };
}

/**
 * A minimal stand-in for the credential an authenticator would hand back.
 *
 * The stage narrows the result with `instanceof PublicKeyCredential`, whose constructor is
 * not callable, so the stand-in borrows the real prototype. Own properties are declared
 * first, shadowing the prototype's getter-only accessors.
 */
function assertionOf(): PublicKeyCredential {
    const bytes = () => Uint8Array.from([1, 2, 3]).buffer;

    return Object.setPrototypeOf(
        {
            id: "credential-id",
            type: "public-key",
            rawId: bytes(),
            response: {
                clientDataJSON: bytes(),
                authenticatorData: bytes(),
                signature: bytes(),
                userHandle: null,
            },
            getClientExtensionResults: () => ({}),
        },
        PublicKeyCredential.prototype,
    ) as PublicKeyCredential;
}

const mounted: HTMLElement[] = [];

let submit: ReturnType<typeof vi.fn>;
let refresh: ReturnType<typeof vi.fn>;
let credentialsGet: ReturnType<typeof vi.fn>;

beforeEach(() => {
    submit = vi.fn().mockResolvedValue(true);
    refresh = vi.fn().mockResolvedValue(true);
    credentialsGet = vi.fn().mockResolvedValue(assertionOf());

    vi.stubGlobal("navigator", {
        ...navigator,
        credentials: { get: credentialsGet },
    });
});

afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();

    for (const element of mounted.splice(0)) {
        element.remove();
    }
});

function createStage() {
    const stage = document.createElement("ak-stage-authenticator-validate-webauthn");

    stage.host = { submit, refresh } as unknown as StageHost;
    stage.deviceChallenge = deviceChallenge;

    document.body.append(stage);
    mounted.push(stage);

    return stage;
}

const retryButton = (stage: HTMLElement) =>
    Array.from(stage.shadowRoot?.querySelectorAll("button") ?? []).find((button) =>
        button.textContent?.includes("Retry authentication"),
    );

const authenticateButton = (stage: HTMLElement) =>
    Array.from(stage.shadowRoot?.querySelectorAll("button") ?? []).find(
        (button) => button.textContent?.trim() === "Authenticate",
    );

const spinning = (stage: HTMLElement) =>
    stage.shadowRoot?.querySelector("ak-empty-state")?.hasAttribute("loading") ?? false;

describe("AuthenticatorValidateStageWebAuthn", () => {
    it("renders a spinner and no retry before the first challenge", async () => {
        const stage = createStage();

        await stage.updateComplete;

        expect(stage.shadowRoot?.textContent).toContain("Authenticating...");
        expect(spinning(stage)).toBe(true);
        expect(retryButton(stage)).toBeUndefined();
    });

    it("submits the assertion and keeps spinning while the flow advances", async () => {
        const stage = createStage();

        stage.challenge = challengeOf();

        await vi.waitFor(() => expect(submit).toHaveBeenCalledOnce());
        await stage.updateComplete;

        expect(credentialsGet).toHaveBeenCalledOnce();
        expect(submit.mock.calls[0][0]).toMatchObject({ webauthn: { id: "credential-id" } });
        expect(submit.mock.calls[0][1]).toEqual({ invisible: true });

        // The regression: no retry button, no error, no flicker out of the spinner.
        expect(retryButton(stage)).toBeUndefined();
        expect(spinning(stage)).toBe(true);
    });

    it("does not start another ceremony when the parent receives a selection acknowledgement", async () => {
        const acknowledgement =
            Promise.withResolvers<Awaited<ReturnType<FlowsApi["flowsExecutorSolve"]>>>();

        vi.spyOn(FlowsApi.prototype, "flowsExecutorSolve").mockReturnValue(acknowledgement.promise);
        const stage = document.createElement("ak-stage-authenticator-validate");
        stage.host = { submit, refresh, loading: false } as unknown as StageHost;
        stage.challenge = challengeOf({ component: "ak-stage-authenticator-validate" });
        document.body.append(stage);
        mounted.push(stage);
        await vi.waitFor(() => expect(submit).toHaveBeenCalledOnce());

        acknowledgement.resolve({
            ...challengeOf(),
            component: "ak-stage-authenticator-validate",
            responseErrors: {
                non_field_errors: [{ code: "invalid", string: "Empty response" }],
            },
        });

        await acknowledgement.promise;
        await stage.updateComplete;
        const child = stage.shadowRoot!.querySelector("ak-stage-authenticator-validate-webauthn")!;
        await child.updateComplete;
        await new Promise(requestAnimationFrame);

        expect(credentialsGet).toHaveBeenCalledOnce();
        expect(submit).toHaveBeenCalledOnce();
    });

    it("offers retry when the ceremony fails", async () => {
        credentialsGet.mockRejectedValue(new DOMException("denied", "NotAllowedError"));

        const stage = createStage();

        stage.challenge = challengeOf();

        await vi.waitFor(() => expect(retryButton(stage)).toBeDefined());

        expect(spinning(stage)).toBe(false);
        expect(stage.shadowRoot?.textContent).toContain("cancelled or timed out");
        expect(submit).not.toHaveBeenCalled();
    });

    it("waits for a fresh server challenge before starting a single retry ceremony", async () => {
        credentialsGet.mockRejectedValue(new DOMException("denied", "NotAllowedError"));

        const stage = createStage();

        stage.challenge = challengeOf();

        await vi.waitFor(() => expect(retryButton(stage)).toBeDefined());

        credentialsGet.mockReturnValue(new Promise(() => {}));

        const retry = retryButton(stage)!;
        retry.click();
        retry.click();
        await stage.updateComplete;

        expect(refresh).toHaveBeenCalledOnce();
        expect(credentialsGet).toHaveBeenCalledOnce();

        stage.deviceChallenge = {
            ...deviceChallenge,
            challenge: { challenge: "AQ==" },
        };

        stage.challenge = challengeOf({ deviceChallenges: [stage.deviceChallenge] });
        await stage.updateComplete;

        expect(credentialsGet).toHaveBeenCalledTimes(2);

        expect(credentialsGet.mock.calls[1][0].publicKey.challenge).toEqual(Uint8Array.from([1]));
    });

    it("renders a response error instead of re-running the ceremony", async () => {
        const stage = createStage();

        stage.challenge = challengeOf({
            responseErrors: { webauthn: [{ code: "invalid", string: "Invalid assertion" }] },
        });

        await stage.updateComplete;

        expect(stage.shadowRoot?.textContent).toContain("Invalid assertion");
        expect(retryButton(stage)).toBeDefined();
        expect(credentialsGet).not.toHaveBeenCalled();
    });

    it("falls back to a generic message for an empty response error", async () => {
        const stage = createStage();

        stage.challenge = challengeOf({
            responseErrors: { webauthn: [{ code: "invalid", string: "" }] },
        });

        await stage.updateComplete;

        expect(stage.shadowRoot?.textContent).toContain("Failed to authenticate");
    });

    it("waits for a user click when userActivation is inactive", async () => {
        vi.stubGlobal("navigator", {
            ...navigator,
            credentials: { get: credentialsGet },
            userActivation: { isActive: false, hasBeenActive: false },
        });

        const stage = createStage();

        stage.challenge = challengeOf();
        await stage.updateComplete;

        expect(credentialsGet).not.toHaveBeenCalled();
        expect(spinning(stage)).toBe(false);
        expect(retryButton(stage)).toBeUndefined();

        const button = authenticateButton(stage);
        expect(button).toBeDefined();

        button!.click();

        await vi.waitFor(() => expect(submit).toHaveBeenCalledOnce());
        expect(credentialsGet).toHaveBeenCalledOnce();
        expect(refresh).not.toHaveBeenCalled();
    });

    it("auto-starts when userActivation is active", async () => {
        vi.stubGlobal("navigator", {
            ...navigator,
            credentials: { get: credentialsGet },
            userActivation: { isActive: true, hasBeenActive: true },
        });

        const stage = createStage();

        stage.challenge = challengeOf();

        await vi.waitFor(() => expect(submit).toHaveBeenCalledOnce());
        expect(credentialsGet).toHaveBeenCalledOnce();
        expect(authenticateButton(stage)).toBeUndefined();
    });
});
