import { FlowExecutor } from "#flow/FlowExecutor";

import { ChallengeTypes, FlowsApi } from "@goauthentik/api";

import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
    document.querySelectorAll("form[data-test-autosubmit]").forEach((form) => form.remove());
    vi.restoreAllMocks();
});

it("preserves and disables the current stage during autosubmit navigation", async () => {
    vi.spyOn(FlowsApi.prototype, "flowsExecutorSolve").mockResolvedValue({
        component: "ak-stage-autosubmit",
        url: "https://example.com/sso",
        attrs: { SAMLResponse: "response" },
    });

    const formSubmit = vi
        .spyOn(HTMLFormElement.prototype, "submit")
        .mockImplementation(function submit(this: HTMLFormElement) {
            this.dataset.testAutosubmit = "true";
        });

    const executor = new FlowExecutor();

    const currentChallenge = {
        component: "ak-stage-authenticator-validate",
    } as ChallengeTypes;

    executor.flowSlug = "test-flow";
    executor.challenge = currentChallenge;

    await executor.submit({ component: "ak-stage-authenticator-validate" }, { invisible: true });

    expect(formSubmit).toHaveBeenCalledOnce();
    expect(executor.challenge).toBe(currentChallenge);
    expect(executor.inert).toBe(true);
});

it("shares one in-flight submission across repeated submits", async () => {
    let resolve!: (challenge: ChallengeTypes) => void;

    const solve = vi
        .spyOn(FlowsApi.prototype, "flowsExecutorSolve")
        .mockReturnValue(new Promise((r) => (resolve = r)));

    const executor = new FlowExecutor();

    executor.flowSlug = "test-flow";
    executor.challenge = { component: "ak-stage-dummy" } as ChallengeTypes;

    const first = executor.submit({ component: "ak-stage-dummy" }, { invisible: true });
    const second = executor.submit({ component: "ak-stage-dummy" }, { invisible: true });

    expect(solve).toHaveBeenCalledOnce();

    resolve({ component: "ak-stage-dummy" } as ChallengeTypes);
    await expect(Promise.all([first, second])).resolves.toEqual([true, true]);

    // Settled, so the next submit makes a new request.
    await executor.submit({ component: "ak-stage-dummy" }, { invisible: true });
    expect(solve).toHaveBeenCalledTimes(2);
});

it("shows a timeout error when the submission is aborted", async () => {
    vi.spyOn(FlowsApi.prototype, "flowsExecutorSolve").mockRejectedValue(
        new Error("Request failed", {
            cause: new DOMException("signal timed out", "TimeoutError"),
        }),
    );

    const executor = new FlowExecutor();

    executor.flowSlug = "test-flow";
    executor.challenge = { component: "ak-stage-dummy" } as ChallengeTypes;

    await expect(
        executor.submit({ component: "ak-stage-dummy" }, { invisible: true }),
    ).resolves.toBe(false);

    expect(executor.challenge).toMatchObject({
        component: "ak-stage-flow-error",
        error: "The request timed out. Please try again.",
    });
});
