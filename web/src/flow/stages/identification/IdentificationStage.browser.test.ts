import "#flow/stages/identification/IdentificationStage";

import type { IdentificationStage } from "#flow/stages/identification/IdentificationStage";

import { FlowDesignationEnum, UserFieldsEnum } from "@goauthentik/api";

import { afterEach, expect, it } from "vitest";

const stages: IdentificationStage[] = [];
const formsBefore = new Set<HTMLFormElement>();

afterEach(() => {
    for (const stage of stages.splice(0)) stage.remove();

    for (const form of document.documentElement.querySelectorAll("form")) {
        if (!formsBefore.has(form)) form.remove();
    }
});

it("hides password-manager helper form inputs from assistive technology and tab order", async () => {
    for (const form of document.documentElement.querySelectorAll("form")) {
        formsBefore.add(form);
    }

    const stage = document.createElement("ak-stage-identification") as IdentificationStage;

    stage.challenge = {
        userFields: [UserFieldsEnum.Username],
        passwordFields: false,
        flowDesignation: FlowDesignationEnum.Authentication,
        primaryAction: "Login",
        allowShowPassword: false,
        showSourceLabels: false,
        enableRememberMe: false,
        passkeyChallenge: {},
    };

    stages.push(stage);
    document.body.append(stage);
    await stage.updateComplete;

    const helperForm = Array.from(document.documentElement.children).find(
        (el): el is HTMLFormElement => el.tagName === "FORM",
    );

    expect(helperForm).toBeDefined();

    const inputs = Array.from(helperForm!.querySelectorAll("input"));
    expect(inputs.map((input) => input.name)).toEqual(["username", "password", "code"]);

    for (const input of inputs) {
        expect(input.getAttribute("aria-hidden")).toBe("true");
        expect(input.getAttribute("tabindex")).toBe("-1");
        expect(input.type).not.toBe("hidden");
    }
});
