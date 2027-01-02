import "#flow/stages/identification/IdentificationStage";
import { AKFlowSubmitRequest } from "#flow/events";
import type { IdentificationStage } from "#flow/stages/identification/IdentificationStage";

import { FlowDesignationEnum, IdentificationChallenge } from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

function challengeOf(overrides: Partial<IdentificationChallenge> = {}): IdentificationChallenge {
    return {
        component: "ak-stage-identification",
        userFields: ["username"],
        passwordFields: true,
        allowShowPassword: false,
        flowDesignation: FlowDesignationEnum.Authentication,
        primaryAction: "Log in",
        showSourceLabels: false,
        enableRememberMe: false,
        passkeyChallenge: {
            challenge: "AAAA",
            rpId: "localhost",
            allowCredentials: [],
            userVerification: "preferred",
            timeout: 60000,
        },
        ...overrides,
    };
}

/**
 * A minimal stand-in for the credential an authenticator would hand back, see
 * AuthenticatorValidateStageWebAuthn.browser.test.ts.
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

let credentialsGet: ReturnType<typeof vi.fn>;
let modalResult: () => Promise<Credential | null>;
let submitted: AKFlowSubmitRequest[];

beforeEach(() => {
    submitted = [];
    modalResult = () => Promise.resolve(assertionOf());

    // A conditional request stays pending until it is aborted, as in a browser where nobody
    // picks a passkey from autofill.
    credentialsGet = vi.fn((options: CredentialRequestOptions) => {
        if (options.mediation === "conditional") {
            return new Promise((_resolve, reject) => {
                options.signal?.addEventListener("abort", () =>
                    reject(new DOMException("aborted", "AbortError")),
                );
            });
        }

        return modalResult();
    });

    vi.stubGlobal("navigator", {
        ...navigator,
        credentials: { get: credentialsGet },
    });

    vi.spyOn(PublicKeyCredential, "isConditionalMediationAvailable").mockResolvedValue(true);
});

afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();

    for (const element of mounted.splice(0)) {
        element.remove();
    }
});

async function createStage(challenge: IdentificationChallenge) {
    const stage = document.createElement("ak-stage-identification") as IdentificationStage;

    stage.addEventListener(AKFlowSubmitRequest.eventName, (event) => {
        submitted.push(event as AKFlowSubmitRequest);
    });

    stage.challenge = challenge;

    document.body.append(stage);
    mounted.push(stage);

    await stage.updateComplete;

    return stage;
}

const passkeyButton = (stage: HTMLElement) =>
    stage.shadowRoot?.querySelector<HTMLButtonElement>('[data-ouia-component-id="passkey"]') ??
    null;

const conditionalCalls = () =>
    credentialsGet.mock.calls.filter(([options]) => options.mediation === "conditional");

const modalCalls = () =>
    credentialsGet.mock.calls.filter(([options]) => options.mediation !== "conditional");

describe("Identification stage passkey button", () => {
    it("is not offered without a passkey challenge", async () => {
        const stage = await createStage(challengeOf({ passkeyChallenge: null }));

        expect(passkeyButton(stage)).toBeNull();
        expect(credentialsGet).not.toHaveBeenCalled();
    });

    it("aborts autofill, asks for a passkey and submits it", async () => {
        const stage = await createStage(challengeOf());

        await vi.waitFor(() => expect(conditionalCalls()).toHaveLength(1));

        const [conditional] = conditionalCalls()[0];

        passkeyButton(stage)!.click();

        await vi.waitFor(() => expect(submitted).toHaveLength(1));

        expect(conditional.signal?.aborted).toBe(true);
        expect(modalCalls()).toHaveLength(1);
        expect(submitted[0].request.payload).toMatchObject({ passkey: { id: "credential-id" } });
        expect(submitted[0].request.options).toEqual({ invisible: true });
    });

    it("keeps the form and autofill when the prompt is cancelled", async () => {
        modalResult = () => Promise.reject(new DOMException("denied", "NotAllowedError"));

        const stage = await createStage(challengeOf());

        await vi.waitFor(() => expect(conditionalCalls()).toHaveLength(1));

        passkeyButton(stage)!.click();

        await vi.waitFor(() => expect(conditionalCalls()).toHaveLength(2));
        await stage.updateComplete;

        expect(submitted).toHaveLength(0);
        expect(stage.shadowRoot?.querySelector('input[name="uidField"]')).not.toBeNull();
        expect(stage.shadowRoot?.querySelector("ak-flow-input-password")).not.toBeNull();
        expect(stage.shadowRoot?.querySelector(".pf-m-error")).toBeNull();
    });

    it("shows an error when the prompt fails for another reason", async () => {
        modalResult = () => Promise.reject(new DOMException("broken", "SecurityError"));

        const stage = await createStage(challengeOf());

        await vi.waitFor(() => expect(conditionalCalls()).toHaveLength(1));

        passkeyButton(stage)!.click();

        await vi.waitFor(() =>
            expect(stage.shadowRoot?.textContent).toContain("Failed to authenticate"),
        );

        expect(submitted).toHaveLength(0);
        expect(conditionalCalls()).toHaveLength(2);
    });
});
