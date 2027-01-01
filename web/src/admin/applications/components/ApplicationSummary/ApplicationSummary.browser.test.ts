import "#styles/if/authenticated/index.global.css";
import "#admin/applications/components/ak-application-summary";
import { createPaginatedResponse } from "#common/api/responses";

import type { AKApplicationSummary } from "#admin/applications/components/ak-application-summary";

import {
    type Application,
    CoreApi,
    type Flow,
    FlowsApi,
    ModelEnum,
    type OAuth2Provider,
    OutpostsApi,
    PoliciesApi,
    type PolicyBinding,
    PolicyEngineMode,
    type ProxyProvider,
    ProvidersApi,
} from "@goauthentik/api";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const flow = { pk: "flow-1", slug: "default-authorization", name: "Implicit consent" } as Flow;

function makeApplication(metaModelName: string): Application {
    return {
        pk: "app-1",
        slug: "grafana",
        name: "Grafana",
        pbmUuid: "pbm-1",
        provider: 7,
        providerObj: {
            pk: 7,
            name: "grafana-provider",
            verboseName: "Provider",
            metaModelName,
            authenticationFlow: null,
            authorizationFlow: flow.pk,
            invalidationFlow: null,
        },
        backchannelProvidersObj: [],
        policyEngineMode: PolicyEngineMode.Any,
    } as unknown as Application;
}

const forbidden = () =>
    Object.assign(new Error("Forbidden"), { response: new Response(null, { status: 403 }) });

beforeEach(() => {
    vi.spyOn(PoliciesApi.prototype, "policiesBindingsList").mockResolvedValue(
        createPaginatedResponse([]),
    );

    vi.spyOn(FlowsApi.prototype, "flowsInstancesList").mockResolvedValue(
        createPaginatedResponse([flow]),
    );

    vi.spyOn(CoreApi.prototype, "coreBrandsList").mockResolvedValue(createPaginatedResponse([]));

    vi.spyOn(ProvidersApi.prototype, "providersOauth2Retrieve").mockResolvedValue({
        signingKey: null,
        encryptionKey: null,
    } as unknown as OAuth2Provider);

    vi.spyOn(ProvidersApi.prototype, "providersProxyRetrieve").mockResolvedValue({
        certificate: null,
    } as unknown as ProxyProvider);
});

afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
});

async function mount(application: Application) {
    const element = document.createElement("ak-application-summary") as AKApplicationSummary;

    element.application = application;
    document.body.append(element);

    await expect.poll(() => element.renderRoot.querySelector(".path")).not.toBeNull();

    const steps = () =>
        Array.from(element.renderRoot.querySelectorAll<HTMLElement>(".step")).map(
            (step) => step.dataset.step,
        );

    const issues = () =>
        Array.from(element.renderRoot.querySelectorAll<HTMLElement>("[data-issue]")).map(
            (item) => item.dataset.issue,
        );

    return { element, steps, issues };
}

describe("ak-application-summary", () => {
    it("renders three steps for a provider that isn't outpost-backed", async () => {
        const { steps } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersOauth2Oauth2provider),
        );

        expect(steps()).toEqual(["who", "how", "protocol"]);
    });

    it("renders the served-by step for an outpost-backed provider", async () => {
        vi.spyOn(OutpostsApi.prototype, "outpostsInstancesList").mockResolvedValue(
            createPaginatedResponse([]),
        );

        const { steps, issues } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersProxyProxyprovider),
        );

        expect(steps()).toEqual(["who", "how", "protocol", "served-by"]);
        expect(issues()).toEqual(["no-outpost"]);
    });

    it("shows a permission message for a forbidden step without hiding the others", async () => {
        vi.spyOn(OutpostsApi.prototype, "outpostsInstancesList").mockRejectedValue(forbidden());

        const { element, steps } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersProxyProxyprovider),
        );

        const servedBy = element.renderRoot.querySelector('[data-step="served-by"]');

        expect(steps()).toEqual(["who", "how", "protocol", "served-by"]);
        expect(servedBy?.querySelector('[data-state="forbidden"]')).not.toBeNull();
        expect(element.renderRoot.querySelector(".incomplete")).not.toBeNull();
    });

    it("links each resolved flow to its flow page", async () => {
        const { element } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersOauth2Oauth2provider),
        );

        const link = element.renderRoot.querySelector<HTMLAnchorElement>(
            '[data-step="how"] a[href*="flow/flows/default-authorization"]',
        );

        expect(link?.textContent?.trim()).toBe(flow.name);
    });

    it.each([
        [{ groupObj: { pk: "g1", name: "Eng" } }, "Group Eng", "identity/groups/g1"],
        [{ groupObj: { pk: "g1", name: "Eng" }, negate: true }, "Not in group Eng", "groups/g1"],
        [{ userObj: { pk: 4, username: "ada" } }, "User ada", "identity/users/4"],
        [{ userObj: { pk: 4, username: "ada" }, negate: true }, "Not user ada", "users/4"],
        [{ policyObj: { name: "mfa" } }, "Policy mfa", "policy/policies"],
        [{ policyObj: { name: "mfa" }, negate: true }, "Fails policy mfa", "policy/policies"],
    ])("describes and links the binding target %j", async (binding, text, path) => {
        vi.spyOn(PoliciesApi.prototype, "policiesBindingsList").mockResolvedValue(
            createPaginatedResponse([
                { policyObj: null, groupObj: null, userObj: null, ...binding } as PolicyBinding,
            ]),
        );

        const { element } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersOauth2Oauth2provider),
        );

        const item = element.renderRoot.querySelector('[data-step="who"] li');

        expect(item?.textContent?.replace(/\s+/g, " ").trim()).toBe(text);
        expect(item?.querySelector("a")?.getAttribute("href")).toContain(path);
    });

    it("keeps long certificate labels within their step card", async () => {
        const element = document.createElement("ak-application-summary") as AKApplicationSummary;
        element.style.width = "950px";
        element.application = makeApplication(ModelEnum.AuthentikProvidersOauth2Oauth2provider);

        element.loader = () =>
            Promise.resolve({
                bindings: { status: "ok", value: [] },
                flows: { status: "ok", value: [] },
                brandAuthenticationFlow: null,
                certificates: {
                    status: "ok",
                    value: [
                        {
                            pk: "cert-1",
                            name: "authentik Self-signed Certificate With A Very Long Name",
                            certExpiry: new Date(Date.now() + 280 * 24 * 60 * 60 * 1000),
                        } as never,
                    ],
                },
                outposts: null,
            });

        document.body.append(element);

        await expect.poll(() => element.renderRoot.querySelector(".path")).not.toBeNull();

        const step = element.renderRoot.querySelector<HTMLElement>('[data-step="protocol"]')!;
        const label = step.querySelector<HTMLElement>("ak-label")!;

        expect(label.getBoundingClientRect().right).toBeLessThanOrEqual(
            step.getBoundingClientRect().right + 1,
        );
    });

    it("keeps the toolbar in reading order before the path", async () => {
        const { element } = await mount(
            makeApplication(ModelEnum.AuthentikProvidersOauth2Oauth2provider),
        );

        const focusable = Array.from(
            element.renderRoot.querySelectorAll<HTMLElement>("button, a[href]"),
        );

        expect(focusable[0].closest(".toolbar")).not.toBeNull();
        expect(focusable.at(-1)?.closest(".path")).not.toBeNull();
        expect(element.renderRoot.querySelector("[tabindex]")).toBeNull();
    });
});
