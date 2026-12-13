import { FlowExecutor } from "#flow/FlowExecutor";

import {
    ChallengeTypes,
    FlowDesignationEnum,
    FlowsApi,
    IdentificationChallenge,
    PasswordChallenge,
} from "@goauthentik/api";

import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
    document.querySelectorAll("form[data-test-autosubmit]").forEach((form) => form.remove());
    document.querySelectorAll("ak-flow-executor").forEach((executor) => executor.remove());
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

function identificationChallenge(passwordFields: boolean): ChallengeTypes {
    return {
        component: "ak-stage-identification",
        userFields: ["username"],
        passwordFields,
        flowDesignation: FlowDesignationEnum.Authentication,
        primaryAction: "Log in",
        showSourceLabels: false,
    } satisfies IdentificationChallenge as ChallengeTypes;
}

function mountExecutor(challenge: ChallengeTypes) {
    vi.spyOn(FlowsApi.prototype, "flowsExecutorGet").mockResolvedValue(challenge);

    const executor = new FlowExecutor();
    executor.flowSlug = "test-flow";
    document.body.append(executor);
}

/**
 * Finds an input the way password managers such as KeePassXC-Browser do by default: in the
 * document's light DOM, visible, and on top at its own center.
 */
async function findAutofillInput(selector: string): Promise<HTMLInputElement> {
    return vi.waitFor(() => {
        const input = document.body.querySelector<HTMLInputElement>(selector);

        expect(input, selector).not.toBeNull();

        const { x, y, width, height } = input!.getBoundingClientRect();

        expect(width).toBeGreaterThan(0);
        expect(document.elementFromPoint(x + width / 2, y + height / 2)).toBe(input);

        return input!;
    });
}

it("renders a one-screen login form that password managers can fill", async () => {
    const solve = vi
        .spyOn(FlowsApi.prototype, "flowsExecutorSolve")
        .mockReturnValue(new Promise(() => {}));

    mountExecutor(identificationChallenge(true));

    const username = await findAutofillInput('input[autocomplete="username"]');
    const password = await findAutofillInput('input[autocomplete="current-password"]');

    expect(password.form).toBe(username.form);

    // The username field keeps focus once the stage settles, rather than handing it to the
    // first empty field.
    await new Promise(requestAnimationFrame);
    await new Promise(requestAnimationFrame);
    expect(document.activeElement).toBe(username);

    username.value = "akadmin";
    password.value = "hunter2";
    username.form!.requestSubmit();

    await vi.waitFor(() => expect(solve).toHaveBeenCalledOnce());

    expect(solve.mock.calls[0][0].flowChallengeResponseRequest).toMatchObject({
        uidField: "akadmin",
        password: "hunter2",
    });
});

it("renders the password stage where password managers can fill it", async () => {
    const solve = vi
        .spyOn(FlowsApi.prototype, "flowsExecutorSolve")
        .mockResolvedValueOnce({
            component: "ak-stage-password",
            pendingUser: "akadmin",
            pendingUserAvatar: "",
        } satisfies PasswordChallenge as ChallengeTypes)
        .mockReturnValueOnce(new Promise(() => {}));

    mountExecutor(identificationChallenge(false));

    const username = await findAutofillInput('input[autocomplete="username"]');

    username.value = "akadmin";
    username.form!.requestSubmit();

    const password = await findAutofillInput('input[autocomplete="current-password"]');

    expect(document.body.querySelectorAll('input[name="uidField"]')).toHaveLength(0);
    expect(password.form?.elements.namedItem("username")).toHaveProperty("value", "akadmin");

    // The field grabs focus once, then lets the user move on.
    await vi.waitFor(() => expect(document.activeElement).toBe(password));
    // Let the focus observer's next 10ms tick see the focused field and stop.
    await new Promise((resolve) => setTimeout(resolve, 50));

    const continueButton = password.form!.querySelector<HTMLButtonElement>("button[type=submit]")!;

    continueButton.focus();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(document.activeElement).toBe(continueButton);

    password.value = "hunter2";
    password.form!.requestSubmit();

    await vi.waitFor(() => expect(solve).toHaveBeenCalledTimes(2));

    expect(solve.mock.calls[1][0].flowChallengeResponseRequest).toMatchObject({
        password: "hunter2",
    });
});
