import "#flow/stages/identification/IdentificationStage";
import { expect, it, onTestFinished } from "vitest";

it("keeps password manager helper inputs out of assistive technology and tab order", async () => {
    const stage = document.createElement("ak-stage-identification");

    stage.challenge = {
        userFields: ["username"],
        passwordFields: false,
        flowDesignation: "authentication",
        primaryAction: "Log in",
        showSourceLabels: false,
    };

    document.body.append(stage);

    onTestFinished(() => {
        stage.remove();
        document.querySelectorAll("html > form").forEach((form) => form.remove());
    });

    await stage.updateComplete;

    const helpers = [...document.querySelectorAll<HTMLInputElement>("html > form > input")];

    expect(helpers.map((input) => input.autocomplete)).toEqual([
        "username",
        "current-password",
        "one-time-code",
    ]);

    for (const input of helpers) {
        expect(input.getAttribute("aria-hidden")).toBe("true");
        expect(input.tabIndex).toBe(-1);
        expect(input.type).not.toBe("hidden");
    }
});
