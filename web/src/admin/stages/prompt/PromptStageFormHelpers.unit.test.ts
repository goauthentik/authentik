import { describe, expect, it, vi } from "vitest";

const retrievePrompt = vi.fn();
const retrievePolicy = vi.fn();

// The selectors reach the API through `aki`; stub it so the lookups can fail on demand.
vi.mock("#common/api/client", () => ({
    aki: () => ({
        stagesPromptPromptsRetrieve: retrievePrompt,
        policiesAllRetrieve: retrievePolicy,
    }),
}));

const { policiesSelector, promptFieldsSelector } =
    await import("#admin/stages/prompt/PromptStageFormHelpers");

describe("promptFieldsSelector", () => {
    it("keeps the key of a field whose lookup fails", async () => {
        retrievePrompt.mockImplementation(({ promptUuid }: { promptUuid: string }) =>
            promptUuid === "field-a"
                ? Promise.resolve({
                      pk: "field-a",
                      name: "Field A",
                      fieldKey: "a",
                      type: "text",
                  })
                : Promise.reject(new Error("lookup failed")),
        );

        const selected = await promptFieldsSelector(["field-a", "field-b"])([]);

        expect(selected.map(([key]) => key)).toEqual(["field-a", "field-b"]);
    });

    it("returns every field when all lookups succeed", async () => {
        retrievePrompt.mockImplementation(({ promptUuid }: { promptUuid: string }) =>
            Promise.resolve({
                pk: promptUuid,
                name: promptUuid,
                fieldKey: promptUuid,
                type: "text",
            }),
        );

        const selected = await promptFieldsSelector(["field-a", "field-b"])([]);

        expect(selected.map(([key]) => key)).toEqual(["field-a", "field-b"]);
    });
});

describe("policiesSelector", () => {
    it("keeps the key of a policy whose lookup fails", async () => {
        retrievePolicy.mockImplementation(({ policyUuid }: { policyUuid: string }) =>
            policyUuid === "policy-a"
                ? Promise.resolve({
                      pk: "policy-a",
                      name: "Policy A",
                      verboseName: "Policy A",
                  })
                : Promise.reject(new Error("lookup failed")),
        );

        const selected = await policiesSelector(["policy-a", "policy-b"])([]);

        expect(selected.map(([key]) => key)).toEqual(["policy-a", "policy-b"]);
    });
});
