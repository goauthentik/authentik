import "#admin/applications/components/ak-application-summary";
import type { ApplicationSummaryData } from "#admin/applications/components/ApplicationSummary/application-summary";

import {
    type Application,
    type CertificateKeyPair,
    type Flow,
    ModelEnum,
    type Outpost,
    type OutpostHealth,
    type PolicyBinding,
    PolicyEngineMode,
} from "@goauthentik/api";

import type { Meta, StoryObj } from "@storybook/web-components";

import { html } from "lit";

interface Args {
    application: Application;
    data: ApplicationSummaryData;
}

const meta: Meta<Args> = {
    title: "Admin / Applications / Access Path",
    component: "ak-application-summary",
};

export default meta;

type Story = StoryObj<Args>;

const Template: Story = {
    render: ({ application, data }) =>
        html`<ak-application-summary
            .application=${application}
            .loader=${() => Promise.resolve(data)}
        ></ak-application-summary>`,
};

const DAY = 24 * 60 * 60 * 1000;

const flow = (slug: string, name: string) => ({ pk: slug, slug, name }) as Flow;

const keypair = (name: string, days: number) =>
    ({ pk: name, name, certExpiry: new Date(Date.now() + days * DAY) }) as CertificateKeyPair;

function application(metaModelName: string, verboseName: string): Application {
    return {
        pk: "app",
        slug: "grafana",
        name: "Grafana",
        pbmUuid: "pbm",
        provider: 1,
        providerObj: {
            pk: 1,
            name: "grafana-provider",
            verboseName,
            metaModelName,
            authenticationFlow: null,
            authorizationFlow: "default-provider-authorization-implicit-consent",
            invalidationFlow: "default-invalidation-flow",
        },
        backchannelProvidersObj: [],
        policyEngineMode: PolicyEngineMode.Any,
        launchUrl: "https://grafana.example.com",
    } as unknown as Application;
}

const bindings = [
    { pk: "1", order: 0, enabled: true, groupObj: { pk: "g1", name: "Engineering" } },
    { pk: "2", order: 1, enabled: true, groupObj: { pk: "g2", name: "SRE on-call" } },
    { pk: "3", order: 2, enabled: true, negate: true, policyObj: { name: "contractors" } },
    { pk: "4", order: 3, enabled: false, userObj: { pk: 4, username: "akadmin" } },
] as unknown as PolicyBinding[];

const healthyData: ApplicationSummaryData = {
    bindings: { status: "ok", value: bindings },
    flows: {
        status: "ok",
        value: [
            { role: "authentication", uuid: null, flow: null },
            {
                role: "authorization",
                uuid: "default-provider-authorization-implicit-consent",
                flow: flow("default-provider-authorization-implicit-consent", "Implicit consent"),
            },
            {
                role: "invalidation",
                uuid: "default-invalidation-flow",
                flow: flow("default-invalidation-flow", "Default invalidation"),
            },
        ],
    },
    brandAuthenticationFlow: {
        status: "ok",
        value: flow("default-authentication-flow", "Welcome to authentik!"),
    },
    certificates: { status: "ok", value: [keypair("authentik Self-signed Certificate", 284)] },
    outposts: null,
};

export const HealthyOAuth2: Story = {
    ...Template,
    args: {
        application: application(
            ModelEnum.AuthentikProvidersOauth2Oauth2provider,
            "OAuth2/OpenID Provider",
        ),
        data: healthyData,
    },
};

export const ProxyWithoutOutpost: Story = {
    ...Template,
    args: {
        application: application(ModelEnum.AuthentikProvidersProxyProxyprovider, "Proxy Provider"),
        data: {
            ...healthyData,
            certificates: { status: "ok", value: [keypair("grafana-tls", -3)] },
            outposts: { status: "ok", value: [] },
        },
    },
};

export const ProxyWithOutdatedOutpost: Story = {
    ...Template,
    args: {
        application: application(ModelEnum.AuthentikProvidersProxyProxyprovider, "Proxy Provider"),
        data: {
            ...healthyData,
            outposts: {
                status: "ok",
                value: [
                    {
                        outpost: { pk: "o1", name: "authentik Embedded Outpost", type: "proxy" },
                        health: [
                            {
                                uid: "1",
                                lastSeen: new Date(),
                                version: "2026.8.2",
                                versionShould: "2026.11.0",
                                versionOutdated: true,
                            },
                        ],
                    },
                ] as unknown as { outpost: Outpost; health: OutpostHealth[] }[],
            },
        },
    },
};

export const SAMLWithExpiringCertificate: Story = {
    ...Template,
    args: {
        application: application(ModelEnum.AuthentikProvidersSamlSamlprovider, "SAML Provider"),
        data: {
            ...healthyData,
            certificates: {
                status: "ok",
                value: [keypair("saml-signing", 12), keypair("saml-verification", 400)],
            },
        },
    },
};

export const NoProvider: Story = {
    ...Template,
    args: {
        application: {
            ...application(ModelEnum.AuthentikProvidersOauth2Oauth2provider, ""),
            provider: null,
            providerObj: null,
        } as unknown as Application,
        data: { ...healthyData, flows: null, brandAuthenticationFlow: null, certificates: null },
    },
};

export const LimitedPermissions: Story = {
    ...Template,
    args: {
        application: application(ModelEnum.AuthentikProvidersProxyProxyprovider, "Proxy Provider"),
        data: {
            ...healthyData,
            bindings: { status: "forbidden" },
            certificates: { status: "forbidden" },
            outposts: { status: "forbidden" },
        },
    },
};
