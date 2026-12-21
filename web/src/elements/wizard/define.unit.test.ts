import { defineWizard, type WizardStepDefinition } from "./define.js";

import { describe, expect, it } from "vitest";

import { html } from "lit";

interface State {
    type: string | null;
    application: string | null;
    name: string;
    reviewed: boolean;
}

const emptyState = (): State => ({
    type: null,
    application: null,
    name: "",
    reviewed: false,
});

const step = (init: Partial<WizardStepDefinition<State>> & { id: string }) =>
    ({
        label: () => init.id,
        render: () => html``,
        ...init,
    }) satisfies WizardStepDefinition<State>;

const typeStep = step({
    id: "type",
    url: {
        kind: "path",
        read: (state) => state.type ?? undefined,
        write: (state, value) => ({ ...state, type: value }),
    },
    complete: (state) => !!state.type,
});

const applicationStep = step({
    id: "application",
    url: {
        kind: "search",
        key: "application",
        read: (state) => state.application ?? undefined,
        write: (state, value) => ({ ...state, application: value }),
    },
    complete: (state) => !!state.application,
});

const detailsStep = step({ id: "details", complete: (state) => !!state.name });
const protocolStep = step({ id: "protocol", complete: (state) => !!state.name });
const reviewStep = step({ id: "review", complete: (state) => state.reviewed });

const wizard = defineWizard<State>({
    id: "test-wizard",
    initialState: emptyState,
    phases: [
        { id: "choose", label: "Choose type", steps: () => [typeStep, applicationStep] },
        {
            id: "configure",
            label: "Configuration",
            // The branch: a proxy provider configures more than an LDAP one.
            steps: (state) => {
                if (!state.type) return [];

                return state.type === "proxy" ? [detailsStep, protocolStep] : [detailsStep];
            },
        },
        { id: "review", label: "Review", steps: () => [reviewStep] },
    ],
});

describe("phases", () => {
    it("shows every phase from the start, before anything is chosen", () => {
        const phases = wizard.resolve(emptyState());

        expect(phases.map((phase) => phase.label)).toStrictEqual([
            "Choose type",
            "Configuration",
            "Review",
        ]);
    });

    it("marks a phase pending until the answer it depends on exists", () => {
        const phases = wizard.resolve(emptyState());

        expect(phases.find((phase) => phase.id === "configure")?.pending).toBe(true);
    });

    it("expands a phase once its inputs are known", () => {
        const phases = wizard.resolve({ ...emptyState(), type: "ldap" });
        const configure = phases.find((phase) => phase.id === "configure");

        expect(configure?.pending).toBe(false);
        expect(configure?.steps.map((s) => s.id)).toStrictEqual(["details"]);
    });

    it("lets a branch decide how many steps a phase holds", () => {
        const phases = wizard.resolve({ ...emptyState(), type: "proxy" });

        expect(phases.find((phase) => phase.id === "configure")?.steps).toHaveLength(2);
    });

    it("skips a step that cannot be entered", () => {
        const gated = defineWizard<State>({
            id: "gated",
            initialState: emptyState,
            phases: [
                {
                    id: "only",
                    label: "Only",
                    steps: () => [
                        step({ id: "always" }),
                        step({ id: "never", enter: () => false }),
                    ],
                },
            ],
        });

        expect(gated.steps(emptyState()).map((s) => s.id)).toStrictEqual(["always"]);
    });

    it("reports which phase a step belongs to", () => {
        const state = { ...emptyState(), type: "ldap" };

        expect(wizard.phaseOf(state, "details")?.label).toBe("Configuration");
    });
});

describe("landing", () => {
    it("lands on the first step of an empty wizard", () => {
        expect(wizard.landingStep(emptyState())?.id).toBe("type");
    });

    it("lands on the first unanswered step", () => {
        const state = { ...emptyState(), type: "ldap", application: "app" };

        expect(wizard.landingStep(state)?.id).toBe("details");
    });

    it("lands on the last step when everything is answered", () => {
        const state = { type: "ldap", application: "app", name: "x", reviewed: true };

        expect(wizard.landingStep(state)?.id).toBe("review");
    });

    it("honors a requested step that the state justifies", () => {
        const state = { ...emptyState(), type: "ldap", application: "app" };

        expect(wizard.landOn(state, "application")?.id).toBe("application");
    });

    it("walks a requested step back to the first gap", () => {
        // A link straight to the review step, with nothing filled in.
        expect(wizard.landOn(emptyState(), "review")?.id).toBe("type");
    });

    it("ignores a step the wizard does not have", () => {
        const state = { ...emptyState(), type: "ldap" };

        expect(wizard.landOn(state, "nonsense")?.id).toBe("application");
    });

    it("allows going back to an answered step", () => {
        const state = { ...emptyState(), type: "ldap", application: "app" };

        expect(wizard.landOn(state, "type")?.id).toBe("type");
    });
});

describe("hydrating from a URL", () => {
    it("reads a path-bound choice", () => {
        expect(wizard.hydrate(["oauth2"]).type).toBe("oauth2");
    });

    it("reads a search-bound choice", () => {
        expect(wizard.hydrate([], { application: "my-app" }).application).toBe("my-app");
    });

    it("skips past the choice step when the URL already answers it", () => {
        const state = wizard.hydrate(["oauth2"], { application: "my-app" });

        expect(wizard.landingStep(state)?.id).toBe("details");
    });

    it("starts from the initial state for an empty URL", () => {
        expect(wizard.hydrate([])).toStrictEqual(emptyState());
    });

    it("ignores a search parameter no step claims", () => {
        expect(wizard.hydrate([], { nonsense: "x" })).toStrictEqual(emptyState());
    });
});

describe("projecting onto a URL", () => {
    it("writes answered bindings and the active step", () => {
        const state = { ...emptyState(), type: "oauth2", application: "my-app" };

        expect(wizard.locate(state, "details")).toStrictEqual({
            segments: ["oauth2", "details"],
            search: { application: "my-app" },
        });
    });

    it("leaves out an unanswered binding", () => {
        expect(wizard.locate(emptyState(), "type")).toStrictEqual({
            segments: ["type"],
            search: {},
        });
    });

    it("round-trips a location back to the same state", () => {
        const state = { ...emptyState(), type: "proxy", application: "my-app" };
        const { segments, search } = wizard.locate(state, "details");

        // The active step is not a binding; drop it before reading back.
        expect(wizard.hydrate(segments.slice(0, -1), search)).toStrictEqual(state);
    });

    it("keeps field values out of the URL", () => {
        const state = { ...emptyState(), type: "oauth2", name: "a client secret" };
        const { segments, search } = wizard.locate(state, "details");

        expect([...segments, ...Object.values(search)].join(" ")).not.toContain("secret");
    });
});

describe("walking", () => {
    const state = { ...emptyState(), type: "proxy" };

    it("steps forward through an expanded phase", () => {
        expect(wizard.next(state, "details")?.id).toBe("protocol");
    });

    it("steps backward across a phase boundary", () => {
        expect(wizard.previous(state, "details")?.id).toBe("application");
    });

    it("has nothing before the first step", () => {
        expect(wizard.previous(state, "type")).toBeNull();
    });

    it("has nothing after the last step", () => {
        expect(wizard.next(state, "review")).toBeNull();
    });
});

describe("parsing a URL", () => {
    it("reads the trailing segment as the active step", () => {
        expect(wizard.parse(["oauth2", "details"])).toStrictEqual({
            state: { ...emptyState(), type: "oauth2" },
            requested: "details",
        });
    });

    it("treats a lone binding as no step request", () => {
        expect(wizard.parse(["oauth2"])).toStrictEqual({
            state: { ...emptyState(), type: "oauth2" },
            requested: null,
        });
    });

    it("reads an empty URL as the wizard's start", () => {
        expect(wizard.parse([])).toStrictEqual({ state: emptyState(), requested: null });
    });

    it("round-trips what locate wrote", () => {
        const state = { ...emptyState(), type: "proxy", application: "my-app" };
        const { segments, search } = wizard.locate(state, "protocol");

        expect(wizard.parse(segments, search)).toStrictEqual({ state, requested: "protocol" });
    });
});

describe("hostile URLs", () => {
    it("does not read a step id as an answer", () => {
        // `/new/review` names a step, not a provider type.
        expect(wizard.hydrate(["review"]).type).toBeNull();
    });

    it("walks a URL that names only a later step back to the start", () => {
        const { state, requested } = wizard.parse(["review"]);

        expect(wizard.landOn(state, requested)?.id).toBe("type");
    });

    it("still reads an answer that merely resembles one", () => {
        expect(wizard.hydrate(["reviewer"]).type).toBe("reviewer");
    });
});

describe("a URL naming a step that does not exist yet", () => {
    // `details` only exists once a type is chosen, so reading it as the type is what would make
    // it appear — the reading has to be rejected on its own output.
    it("is read as a step request, not as the answer that would create it", () => {
        expect(wizard.parse(["details"])).toStrictEqual({
            state: emptyState(),
            requested: "details",
        });
    });

    it("lands back on the first unanswered step", () => {
        const { state, requested } = wizard.parse(["details"]);

        expect(wizard.landOn(state, requested)?.id).toBe("type");
    });
});
