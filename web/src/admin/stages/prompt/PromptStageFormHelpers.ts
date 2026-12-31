import { aki } from "#common/api/client";

import { DualSelectPair } from "#elements/ak-dual-select/types";

import { PoliciesApi, Policy, Prompt, StagesApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";

const promptToSelect = (p: Prompt) => [
    p.pk,
    msg(str`${p.name} ("${p.fieldKey}", of type ${p.type})`),
    p.name,
    p,
];

/**
 * The pair for a selected entry whose lookup failed. Keeping its key in the selected list
 * means saving the form preserves the entry instead of silently dropping it; the editor can
 * still remove it by hand.
 */
const failedToLoadPair = (id: string) => [id, msg(str`Failed to load (${id})`), id, undefined];

export async function promptFieldsProvider(page = 1, search = "") {
    const prompts = await aki(StagesApi).stagesPromptPromptsList({
        ordering: "field_name,order",
        pageSize: 20,
        search: search.trim(),
        page,
    });

    return {
        pagination: prompts.pagination,
        options: prompts.results.map(promptToSelect),
    };
}

export function promptFieldsSelector(instanceFields: string[] | undefined) {
    if (!instanceFields) {
        return async (options: DualSelectPair<Prompt>[]) =>
            options.filter(([_0, _1, _2, prompt]: DualSelectPair<Prompt>) => prompt !== undefined);
    }

    return async () => {
        const stages = aki(StagesApi);

        const prompts = await Promise.allSettled(
            instanceFields.map((instanceId) =>
                stages.stagesPromptPromptsRetrieve({ promptUuid: instanceId }),
            ),
        );

        return prompts.map((p, index) =>
            p.status === "fulfilled"
                ? promptToSelect(p.value)
                : failedToLoadPair(instanceFields[index]),
        );
    };
}

const policyToSelect = (p: Policy) => [p.pk, `${p.name} (${p.verboseName})`, p.name, p];

export async function policiesProvider(page = 1, search = "") {
    const policies = await aki(PoliciesApi).policiesAllList({
        ordering: "name",
        pageSize: 20,
        search: search.trim(),
        page,
    });

    return {
        pagination: policies.pagination,
        options: policies.results.map(policyToSelect),
    };
}

export function policiesSelector(instancePolicies: string[] | undefined) {
    if (!instancePolicies) {
        return async (options: DualSelectPair<Policy>[]) =>
            options.filter(([_0, _1, _2, policy]: DualSelectPair<Policy>) => policy !== undefined);
    }

    return async () => {
        const policy = aki(PoliciesApi);

        const policies = await Promise.allSettled(
            instancePolicies.map((instanceId) =>
                policy.policiesAllRetrieve({ policyUuid: instanceId }),
            ),
        );

        return policies.map((p, index) =>
            p.status === "fulfilled"
                ? policyToSelect(p.value)
                : failedToLoadPair(instancePolicies[index]),
        );
    };
}
