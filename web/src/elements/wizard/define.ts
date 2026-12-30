/**
 * @file The wizard model: phases, steps, and the rules that turn a URL into a place in the flow.
 *   A wizard is declared rather than assembled from slotted elements, for three reasons. Its shape
 *   can be read without a DOM, so the rail and the replay rules are testable in isolation. Its
 *   steps can be computed, so a branch chooses what comes next instead of the wizard splicing its
 *   own step list. And its state can be projected onto a URL, so a step is a place you can link
 *   to, reload, and come back to.
 *   **Phases are the journey; steps are what a phase turns into.** A wizard's phases are fixed at
 *   declaration — "Choose type", "Configuration", "Review" — so the rail is honest from the first
 *   paint, before anything has been chosen. A phase expands into its steps once the state they
 *   depend on exists, and shows as pending until then. This is what stops a one-item rail from
 *   growing under the user as they answer.
 *   **The URL carries the shape of the journey, never its contents.** A step may bind the choice
 *   that decides which steps follow — a provider type, an application — and nothing else. Field
 *   values stay in memory: they are long, often secret, and a URL is read by browser history, the
 *   `Referer` header, access logs and error reporting alike.
 */

import { type SlottedTemplateResult } from "#elements/types";

//#region Steps

/**
 * Where a step's answer lives in the URL.
 *
 * `path` appends a segment, for a choice that names what is being created
 * (`/core/providers/new/oauth2`). `search` adds a parameter, for context handed in from elsewhere
 * (`?application=my-app`).
 */
export interface WizardURLBinding<S> {
    kind: "path" | "search";

    /**
     * The search parameter's name. Unused by a `path` binding, which is positional.
     */
    key?: string;

    /**
     * The value to put in the URL, or `undefined` when the step is unanswered.
     */
    read: (state: S) => string | undefined;

    /**
     * Merge a value read back out of the URL into the state.
     */
    write: (state: S, value: string) => S;
}

export interface WizardStepContext<S> {
    state: S;

    /**
     * Merge a change into the wizard's state.
     */
    update: (change: Partial<S>) => void;
}

export interface WizardStepDefinition<S> {
    /**
     * The step's URL slug and its id in the rail.
     */
    id: string;

    label: (state: S) => string;

    /**
     * What this step contributes to the URL, if anything.
     */
    url?: WizardURLBinding<S>;

    /**
     * Whether the step may be entered at all. A step that cannot be entered is skipped, as a
     * provider type with nothing to configure would be.
     *
     * Defaults to always.
     */
    enter?: (state: S) => boolean;

    /**
     * Whether the step has been answered. Replay stops at the first step that has not.
     *
     * Defaults to answered, for a step that only shows something.
     */
    complete?: (state: S) => boolean;

    render: (context: WizardStepContext<S>) => SlottedTemplateResult;
}

//#endregion

//#region Phases

export interface WizardPhaseDefinition<S> {
    id: string;

    /**
     * What the rail calls this phase, before and after it expands.
     */
    label: string;

    /**
     * The steps this phase becomes, given what is known so far. An empty list leaves the phase
     * pending in the rail.
     */
    steps: (state: S) => WizardStepDefinition<S>[];
}

/**
 * A phase as the rail renders it.
 */
export interface ResolvedPhase<S> {
    id: string;
    label: string;
    steps: WizardStepDefinition<S>[];

    /**
     * Whether the phase is waiting on an earlier answer to know what it contains.
     */
    pending: boolean;
}

//#endregion

//#region Definition

export interface WizardDefinitionInit<S> {
    id: string;

    /**
     * The state a wizard starts from, before the URL is read.
     */
    initialState: () => S;

    phases: WizardPhaseDefinition<S>[];
}

/**
 * A wizard's URL, split into the part that is path segments and the part that is search
 * parameters.
 */
export interface WizardLocation {
    /**
     * Path segments contributed by answered `path`-bound steps, followed by the active step's id.
     */
    segments: string[];

    search: Record<string, string>;
}

export class Wizard<S> {
    public readonly id: string;
    public readonly phases: readonly WizardPhaseDefinition<S>[];

    readonly #initialState: () => S;

    public constructor({ id, initialState, phases }: WizardDefinitionInit<S>) {
        this.id = id;
        this.phases = phases;
        this.#initialState = initialState;
    }

    public initialState(): S {
        return this.#initialState();
    }

    /**
     * Expand each phase against the state.
     */
    public resolve(state: S): ResolvedPhase<S>[] {
        return this.phases.map((phase) => {
            const steps = phase.steps(state).filter((step) => enterable(step, state));

            return {
                id: phase.id,
                label: phase.label,
                steps,
                pending: steps.length === 0,
            };
        });
    }

    /**
     * Every enterable step, in the order they are walked.
     */
    public steps(state: S): WizardStepDefinition<S>[] {
        return this.resolve(state).flatMap((phase) => phase.steps);
    }

    public step(state: S, id: string): WizardStepDefinition<S> | null {
        return this.steps(state).find((step) => step.id === id) ?? null;
    }

    /**
     * The phase a step belongs to.
     */
    public phaseOf(state: S, id: string): ResolvedPhase<S> | null {
        return this.resolve(state).find((phase) => phase.steps.some((s) => s.id === id)) ?? null;
    }

    /**
     * The first step that has not been answered, which is as far into the wizard as the state
     * justifies going.
     *
     * With every step answered, this is the last step: a fully specified deep link lands on the
     * end of the wizard rather than past it.
     */
    public landingStep(state: S): WizardStepDefinition<S> | null {
        const steps = this.steps(state);

        return steps.find((step) => !completed(step, state)) ?? steps.at(-1) ?? null;
    }

    /**
     * Where a requested step actually lands.
     *
     * A step may be entered when every step before it has been answered; otherwise the wizard
     * lands on the first gap. This is what makes a hand-edited or stale URL safe: it can only ever
     * take you as far as the state it carries.
     *
     * @param state The state, already hydrated from the URL.
     * @param requested The step id the URL asked for, if any.
     */
    public landOn(state: S, requested?: string | null): WizardStepDefinition<S> | null {
        const steps = this.steps(state);
        const landing = this.landingStep(state);

        if (!requested) return landing;

        const requestedIndex = steps.findIndex((step) => step.id === requested);

        if (requestedIndex === -1) return landing;

        const landingIndex = landing ? steps.indexOf(landing) : -1;

        // Going back to an answered step is always allowed; going forward past a gap is not.
        if (landingIndex !== -1 && requestedIndex > landingIndex) return landing;

        return steps[requestedIndex];
    }

    public next(state: S, id: string): WizardStepDefinition<S> | null {
        const steps = this.steps(state);
        const index = steps.findIndex((step) => step.id === id);

        return index === -1 ? null : (steps[index + 1] ?? null);
    }

    public previous(state: S, id: string): WizardStepDefinition<S> | null {
        const steps = this.steps(state);
        const index = steps.findIndex((step) => step.id === id);

        return index <= 0 ? null : (steps[index - 1] ?? null);
    }

    /**
     * Read a wizard's state back out of a URL.
     *
     * Path segments are consumed in step order by the `path`-bound steps, so a segment only ever
     * feeds the step that wrote it.
     *
     * @param segments The path segments after the wizard's mount point.
     * @param search The search parameters.
     */
    public hydrate(segments: readonly string[], search: Record<string, string> = {}): S {
        let state = this.initialState();
        let cursor = 0;

        // Steps are re-read each pass: an earlier binding can change which steps exist.
        for (;;) {
            const steps = this.steps(state);
            const bound = steps.filter((step) => step.url?.kind === "path");
            const step = bound[cursor];
            const segment = segments[cursor];

            if (!step || segment === undefined) break;

            // A segment that names a step is a place in the wizard, not an answer to it. Without
            // this, a stale or hand-written URL turns a step id into a bogus answer, and the
            // wizard then believes a question was answered that never was.
            if (steps.some((candidate) => candidate.id === segment)) break;

            state = step.url!.write(state, segment);
            cursor += 1;
        }

        for (const step of this.steps(state)) {
            const binding = step.url;

            if (binding?.kind !== "search" || !binding.key) continue;

            const value = search[binding.key];

            if (value === undefined) continue;

            state = binding.write(state, value);
        }

        return state;
    }

    /**
     * Split a URL into the state it carries and the step it asks for.
     *
     * The active step is the last segment, when it names a step; everything before it is a
     * binding. A binding whose value happens to equal a step id is read as the step — the cost of
     * a URL that stays legible, and avoided by not naming a step after a value.
     *
     * @param segments The path segments after the wizard's mount point.
     * @param search The search parameters.
     */
    public parse(
        segments: readonly string[],
        search: Record<string, string> = {},
    ): { state: S; requested: string | null } {
        const last = segments.at(-1);

        if (last === undefined) {
            return { state: this.hydrate(segments, search), requested: null };
        }

        const withoutStep = this.hydrate(segments.slice(0, -1), search);

        if (this.steps(withoutStep).some((step) => step.id === last)) {
            return { state: withoutStep, requested: last };
        }

        // The step the segment names may be one that only exists further in — a configuration
        // step that appears once a type is chosen. Reading the segment as an answer is what
        // makes it appear, so a reading that conjures its own step is no reading at all.
        const withBinding = this.hydrate(segments, search);

        if (this.steps(withBinding).some((step) => step.id === last)) {
            return { state: withoutStep, requested: last };
        }

        return { state: withBinding, requested: null };
    }

    /**
     * Project the state and the active step onto a URL.
     */
    public locate(state: S, activeStepId: string | null): WizardLocation {
        const segments: string[] = [];
        const searchParams: Record<string, string> = {};

        for (const step of this.steps(state)) {
            const binding = step.url;

            if (!binding) continue;

            const value = binding.read(state);

            if (value === undefined || value === "") continue;

            if (binding.kind === "path") {
                segments.push(value);
            } else if (binding.key) {
                searchParams[binding.key] = value;
            }
        }

        if (activeStepId) {
            segments.push(activeStepId);
        }

        return { segments, search: searchParams };
    }
}

function enterable<S>(step: WizardStepDefinition<S>, state: S): boolean {
    return step.enter?.(state) ?? true;
}

function completed<S>(step: WizardStepDefinition<S>, state: S): boolean {
    return step.complete?.(state) ?? true;
}

/**
 * Declare a wizard.
 *
 * @see {@linkcode Wizard} for what the host does with it.
 */
export function defineWizard<S>(init: WizardDefinitionInit<S>): Wizard<S> {
    return new Wizard(init);
}

//#endregion
