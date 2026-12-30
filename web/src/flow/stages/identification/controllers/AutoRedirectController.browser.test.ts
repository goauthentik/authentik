import { injectBrand } from "#common/brand";

import { AKFlowUpdateChallengeRequest } from "#flow/events";
import AutoRedirect from "#flow/stages/identification/controllers/AutoRedirectController";
import type { IdentificationHost } from "#flow/stages/identification/IdentificationStage";
import { Broadcast } from "#flow/tabs/broadcast";

import { IdentificationChallenge, LoginChallengeTypes } from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ReactiveController } from "lit";

const sourceRedirectChallenge: LoginChallengeTypes = {
    component: "xak-flow-redirect",
    to: "/source/oauth/login/test-source/",
};

function makeSingleSourceChallenge(): IdentificationChallenge {
    return {
        component: "ak-stage-identification",
        userFields: [],
        passwordFields: false,
        allowShowPassword: false,
        applicationPre: "",
        flowDesignation: "authentication",
        primaryAction: "Log in",
        sources: [
            {
                name: "Test Source",
                challenge: sourceRedirectChallenge,
            },
        ],
        showSourceLabels: true,
        enableRememberMe: false,
    };
}

class FakeIdentificationHost extends EventTarget {
    public challenge: IdentificationChallenge | null = null;
    public isConnected = true;

    public addController(_controller: ReactiveController) {}
    public removeController(_controller: ReactiveController) {}
    public requestUpdate() {}
    public updateComplete = Promise.resolve(true);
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

describe("AutoRedirectController", () => {
    it("retries after the wait period and redirects once the sign-in can be claimed", async () => {
        vi.useFakeTimers();

        const host = new FakeIdentificationHost();
        const controller = new AutoRedirect(host as unknown as IdentificationHost);
        const redirected = vi.fn();

        host.addEventListener(AKFlowUpdateChallengeRequest.eventName, redirected);

        vi.spyOn(Broadcast.shared, "discoverTabs").mockResolvedValue(new Set());
        vi.spyOn(Broadcast.shared, "announceSignIn").mockImplementation(() => {});

        const signInWaitRemaining = vi
            .spyOn(Broadcast.shared, "signInWaitRemaining")
            .mockReturnValueOnce(1_000)
            .mockReturnValueOnce(0);

        host.challenge = makeSingleSourceChallenge();
        controller.hostUpdate();

        await vi.waitFor(() => expect(signInWaitRemaining).toHaveBeenCalledTimes(1));
        expect(redirected).not.toHaveBeenCalled();

        await vi.advanceTimersByTimeAsync(1_000);

        await vi.waitFor(() => expect(redirected).toHaveBeenCalledOnce());
    });

    it("cancels its pending retry timer when disconnected", async () => {
        vi.useFakeTimers();

        const host = new FakeIdentificationHost();
        const controller = new AutoRedirect(host as unknown as IdentificationHost);
        const redirected = vi.fn();

        host.addEventListener(AKFlowUpdateChallengeRequest.eventName, redirected);

        vi.spyOn(Broadcast.shared, "discoverTabs").mockResolvedValue(new Set());

        const announceSignIn = vi
            .spyOn(Broadcast.shared, "announceSignIn")
            .mockImplementation(() => {});

        const signInWaitRemaining = vi
            .spyOn(Broadcast.shared, "signInWaitRemaining")
            .mockReturnValue(1_000);

        host.challenge = makeSingleSourceChallenge();
        controller.hostUpdate();

        await vi.waitFor(() => expect(signInWaitRemaining).toHaveBeenCalledTimes(1));

        host.isConnected = false;
        controller.hostDisconnected();

        await vi.advanceTimersByTimeAsync(5_000);

        expect(signInWaitRemaining).toHaveBeenCalledTimes(1);
        expect(announceSignIn).not.toHaveBeenCalled();
        expect(redirected).not.toHaveBeenCalled();
    });
});
