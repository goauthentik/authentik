import { MessageLevel } from "#common/messages";

import { MessageContainer } from "#elements/messages/MessageContainer";

import { FlowExecutor } from "#flow/FlowExecutor";

import {
    ChallengeTypes,
    FlowLayoutEnum,
    FlowMessageLevelEnum,
    FlowsApi,
    ShellChallenge,
} from "@goauthentik/api";

import { afterEach, describe, expect, it, vi } from "vitest";

const mounted: HTMLElement[] = [];

afterEach(() => {
    document.querySelectorAll("form[data-test-autosubmit]").forEach((form) => form.remove());
    mounted.splice(0).forEach((element) => element.remove());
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

describe("challenge messages", () => {
    function createChallenge(layout: FlowLayoutEnum, message: string): ChallengeTypes {
        return {
            component: "xak-flow-shell",
            body: "",
            flowInfo: {
                title: "Test flow",
                background: "/static/dist/assets/images/flow_background.jpg",
                cancelUrl: "/flows/-/cancel/",
                layout,
                messages: [{ level: FlowMessageLevelEnum.Error, message }],
            },
        } satisfies ShellChallenge as ChallengeTypes;
    }

    /**
     * Mount an executor which receives the given challenge from the API, the way it does when a
     * flow is loaded.
     */
    async function mountExecutor(challenge: ChallengeTypes) {
        vi.spyOn(FlowsApi.prototype, "flowsExecutorGet").mockResolvedValue(challenge);

        const addMessage = vi.spyOn(MessageContainer.prototype, "addMessage");

        const container = document.createElement("ak-message-container");
        const executor = new FlowExecutor();

        executor.flowSlug = "test-flow";

        document.body.append(container, executor);
        mounted.push(container, executor);

        await vi.waitFor(() => expect(executor.challenge).toBe(challenge));
        await executor.updateComplete;

        return { executor, addMessage };
    }

    it("shows the messages of a challenge once", async () => {
        const { executor, addMessage } = await mountExecutor(
            createChallenge(FlowLayoutEnum.Stacked, "Too many attempts."),
        );

        expect(addMessage).toHaveBeenCalledOnce();

        expect(addMessage).toHaveBeenCalledWith(
            { level: MessageLevel.error, message: "Too many attempts." },
            false,
        );

        executor.challenge = createChallenge(FlowLayoutEnum.Stacked, "Email sent.");
        await executor.updateComplete;

        expect(addMessage).toHaveBeenCalledTimes(2);

        expect(addMessage).toHaveBeenLastCalledWith(
            { level: MessageLevel.error, message: "Email sent." },
            false,
        );
    });

    it("does not show the messages again when the theme changes", async () => {
        const { executor, addMessage } = await mountExecutor(
            createChallenge(FlowLayoutEnum.Stacked, "Too many attempts."),
        );

        executor.activeTheme = executor.activeTheme === "dark" ? "light" : "dark";
        await executor.updateComplete;

        expect(addMessage).toHaveBeenCalledOnce();
    });

    it("shows the messages of a challenge using a frame background layout", async () => {
        const { addMessage } = await mountExecutor(
            createChallenge(FlowLayoutEnum.SidebarLeftFrameBackground, "Too many attempts."),
        );

        expect(addMessage).toHaveBeenCalledOnce();
    });
});
