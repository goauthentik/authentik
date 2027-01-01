import { aki } from "#common/api/client";
import { isCausedByAbortError, isResponseErrorLike } from "#common/errors/network";

import {
    ApplicationSummaryData,
    FlowRole,
    FlowSlot,
    Loaded,
    OutpostEntry,
} from "#admin/applications/components/ApplicationSummary/applicationIssues";

import {
    Application,
    CoreApi,
    CryptoApi,
    Flow,
    FlowsApi,
    OutpostsApi,
    OutpostTypeEnum,
    PoliciesApi,
    ProviderModelEnum,
    ProvidersApi,
} from "@goauthentik/api";

type CertificateRefs = Array<string | null | undefined>;

type ProviderType = Exclude<ProviderModelEnum, typeof ProviderModelEnum.UnknownDefaultOpenApi>;

type OutpostType = Exclude<OutpostTypeEnum, typeof OutpostTypeEnum.UnknownDefaultOpenApi>;

// The provider type that each outpost type serves. Mirrors `validate_providers` in
// `authentik/outposts/api/outposts.py`.
const ProviderByOutpost = {
    [OutpostTypeEnum.Proxy]: ProviderModelEnum.AuthentikProvidersProxyProxyprovider,
    [OutpostTypeEnum.Ldap]: ProviderModelEnum.AuthentikProvidersLdapLdapprovider,
    [OutpostTypeEnum.Radius]: ProviderModelEnum.AuthentikProvidersRadiusRadiusprovider,
    [OutpostTypeEnum.Rac]: ProviderModelEnum.AuthentikProvidersRacRacprovider,
} as const satisfies Record<OutpostType, ProviderType>;

// This and the above ensure that if a new outpost is added to the OutpostTypeEnum and
// a corresponding handler is not provided here, typechecking will fail, enforcing
// exhaustive display of outposts in our product.
type OutpostFor<P extends ProviderType> = P extends (typeof ProviderByOutpost)[OutpostType]
    ? { [O in OutpostType]: (typeof ProviderByOutpost)[O] extends P ? O : never }[OutpostType]
    : null;

interface ProviderChecks {
    /** The outpost type that serves this provider, or null if it needs none. */
    outpost: OutpostType | null;
    /** Loads the certificate references, or null if there are none to check. */
    certificates: ((id: number, init: RequestInit) => Promise<CertificateRefs>) | null;
}

// Exhaustive: a new provider type will block compilation of the front-end until it's added to this
// table.
const ChecksByProvider: {
    [P in ProviderType]: ProviderChecks & { outpost: OutpostFor<P> };
} = {
    [ProviderModelEnum.AuthentikProvidersOauth2Oauth2provider]: {
        outpost: null,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersOauth2Retrieve({ id }, init)
                .then((p) => [p.signingKey, p.encryptionKey]),
    },
    [ProviderModelEnum.AuthentikProvidersProxyProxyprovider]: {
        outpost: OutpostTypeEnum.Proxy,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersProxyRetrieve({ id }, init)
                .then((p) => [p.certificate]),
    },
    [ProviderModelEnum.AuthentikProvidersSamlSamlprovider]: {
        outpost: null,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersSamlRetrieve({ id }, init)
                .then((p) => [p.signingKp, p.verificationKp, p.encryptionKp]),
    },
    [ProviderModelEnum.AuthentikProvidersWsFederationWsfederationprovider]: {
        outpost: null,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersWsfedRetrieve({ id }, init)
                .then((p) => [p.signingKp, p.encryptionKp]),
    },
    [ProviderModelEnum.AuthentikProvidersLdapLdapprovider]: {
        outpost: OutpostTypeEnum.Ldap,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersLdapRetrieve({ id }, init)
                .then((p) => [p.certificate]),
    },
    [ProviderModelEnum.AuthentikProvidersRadiusRadiusprovider]: {
        outpost: OutpostTypeEnum.Radius,
        certificates: (id, init) =>
            aki(ProvidersApi)
                .providersRadiusRetrieve({ id }, init)
                .then((p) => [p.certificate]),
    },
    [ProviderModelEnum.AuthentikProvidersRacRacprovider]: {
        outpost: OutpostTypeEnum.Rac,
        certificates: null,
    },
    [ProviderModelEnum.AuthentikProvidersScimScimprovider]: {
        outpost: null,
        certificates: null,
    },
    [ProviderModelEnum.AuthentikProvidersSsfSsfprovider]: {
        outpost: null,
        certificates: null,
    },
    [ProviderModelEnum.AuthentikProvidersGoogleWorkspaceGoogleworkspaceprovider]: {
        outpost: null,
        certificates: null,
    },
    [ProviderModelEnum.AuthentikProvidersMicrosoftEntraMicrosoftentraprovider]: {
        outpost: null,
        certificates: null,
    },
};

const checksFor = (metaModelName: string): ProviderChecks | undefined => {
    const checks: Partial<Record<string, ProviderChecks>> = ChecksByProvider;

    return checks[metaModelName];
};

async function settle<T>(promise: Promise<T>): Promise<Loaded<T>> {
    try {
        return { status: "ok", value: await promise };
    } catch (error) {
        if (isCausedByAbortError(error)) {
            throw error;
        }

        if (isResponseErrorLike(error) && error.response.status === 403) {
            return { status: "forbidden" };
        }

        return { status: "error", error };
    }
}

const findFlow = (uuid: string, init: RequestInit): Promise<Flow | null> =>
    aki(FlowsApi)
        .flowsInstancesList({ flowUuid: uuid }, init)
        .then((response) => response.results[0] ?? null);

export type ApplicationSummaryLoader = (
    application: Application,
    signal: AbortSignal,
) => Promise<ApplicationSummaryData>;

// Loads every step in two phases, because the latter needs info from the former. A failed request
// only affects its own step.
//
export const loadApplicationSummary: ApplicationSummaryLoader = async (application, signal) => {
    const init: RequestInit = { signal };
    const provider = application.providerObj;
    const checks = provider ? checksFor(provider.metaModelName) : undefined;

    const [bindings, refs, outposts, brandFlowUuid] = await Promise.all([
        settle(
            aki(PoliciesApi)
                .policiesBindingsList({ target: application.pbmUuid, pageSize: 100 }, init)
                .then((response) => response.results),
        ),
        provider && checks?.certificates ? settle(checks.certificates(provider.pk, init)) : null,
        provider && checks?.outpost
            ? settle(
                  aki(OutpostsApi)
                      .outpostsInstancesList({ providersByPk: [provider.pk] }, init)
                      .then((response) => response.results),
              )
            : null,
        provider && !provider.authenticationFlow
            ? settle(
                  aki(CoreApi)
                      .coreBrandsList({ _default: true }, init)
                      .then((response) => response.results[0]?.flowAuthentication ?? null),
              )
            : null,
    ]);

    // Key order is display order.
    const flowUuids: Record<FlowRole, string | null | undefined> | null = provider
        ? {
              authentication: provider.authenticationFlow,
              authorization: provider.authorizationFlow,
              invalidation: provider.invalidationFlow,
          }
        : null;

    const [flows, brandAuthenticationFlow, certificates, outpostEntries] = await Promise.all([
        flowUuids
            ? settle(
                  Promise.all(
                      (Object.keys(flowUuids) as FlowRole[]).map(
                          async (role): Promise<FlowSlot> => {
                              const uuid = flowUuids[role] || null;

                              return { role, uuid, flow: uuid ? await findFlow(uuid, init) : null };
                          },
                      ),
                  ),
              )
            : null,
        brandFlowUuid?.status === "ok"
            ? settle(
                  brandFlowUuid.value ? findFlow(brandFlowUuid.value, init) : Promise.resolve(null),
              )
            : brandFlowUuid,
        refs?.status === "ok"
            ? settle(
                  Promise.all(
                      [...new Set(refs.value.filter((ref): ref is string => !!ref))].map((kpUuid) =>
                          aki(CryptoApi).cryptoCertificatekeypairsRetrieve({ kpUuid }, init),
                      ),
                  ),
              )
            : refs,
        outposts?.status === "ok"
            ? settle(
                  Promise.all(
                      outposts.value.map(async (outpost): Promise<OutpostEntry> => ({
                          outpost,
                          health: await aki(OutpostsApi).outpostsInstancesHealthList(
                              { uuid: outpost.pk },
                              init,
                          ),
                      })),
                  ),
              )
            : outposts,
    ]);

    return { bindings, flows, brandAuthenticationFlow, certificates, outposts: outpostEntries };
};

//#endregion

export const BINDINGS_SHOWN = 5;
