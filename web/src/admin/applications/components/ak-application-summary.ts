import "#elements/EmptyState";
import "#elements/ak-label";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFCard from "@patternfly/patternfly/components/Card/card.css";

import { aki } from "#common/api/client";
import {
    isCausedByAbortError,
    isResponseErrorLike,
    pluckErrorDetail,
} from "#common/errors/network";
import { formatElapsedTime } from "#common/temporal";
import { plural } from "#common/ui/locale/plurals";

import { AKElement } from "#elements/Base";
import { modalInvoker } from "#elements/dialogs";
import { toAdminInterface } from "#elements/router/core/interfaces";

import { ApplicationCheckAccessForm } from "#admin/applications/ApplicationCheckAccessForm";
import { ApplicationForm } from "#admin/applications/ApplicationForm";
import Styles from "#admin/applications/components/ApplicationSummary/ak-application-summary.css";
import {
    ApplicationSummaryData,
    certificateState,
    describeApplicationIssues,
    FlowRole,
    FlowSlot,
    isBindingEnabled,
    Loaded,
    OutpostEntry,
    Issue,
    IssueSeverities,
} from "#admin/applications/components/ApplicationSummary/application-summary";

import {
    Application,
    CertificateKeyPair,
    CoreApi,
    CryptoApi,
    Flow,
    FlowsApi,
    ModelEnum,
    Outpost,
    OutpostHealth,
    OutpostsApi,
    PoliciesApi,
    PolicyBinding,
    PolicyEngineMode,
    ProvidersApi,
} from "@goauthentik/api";

import { match, P } from "ts-pattern";

import { msg, str } from "@lit/localize";
import { Task, TaskStatus } from "@lit/task";
import { html, nothing, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

//#region Loading

type CertificateRefs = Array<string | null | undefined>;

/** Certificate references per provider type. Types not listed get no certificate checks. */
const ProviderCertificates: Partial<
    Record<string, (id: number, init: RequestInit) => Promise<CertificateRefs>>
> = {
    [ModelEnum.AuthentikProvidersOauth2Oauth2provider]: (id, init) =>
        aki(ProvidersApi)
            .providersOauth2Retrieve({ id }, init)
            .then((p) => [p.signingKey, p.encryptionKey]),
    [ModelEnum.AuthentikProvidersProxyProxyprovider]: (id, init) =>
        aki(ProvidersApi)
            .providersProxyRetrieve({ id }, init)
            .then((p) => [p.certificate]),
    [ModelEnum.AuthentikProvidersSamlSamlprovider]: (id, init) =>
        aki(ProvidersApi)
            .providersSamlRetrieve({ id }, init)
            .then((p) => [p.signingKp, p.verificationKp, p.encryptionKp]),
    [ModelEnum.AuthentikProvidersWsFederationWsfederationprovider]: (id, init) =>
        aki(ProvidersApi)
            .providersWsfedRetrieve({ id }, init)
            .then((p) => [p.signingKp, p.encryptionKp]),
    [ModelEnum.AuthentikProvidersLdapLdapprovider]: (id, init) =>
        aki(ProvidersApi)
            .providersLdapRetrieve({ id }, init)
            .then((p) => [p.certificate]),
    [ModelEnum.AuthentikProvidersRadiusRadiusprovider]: (id, init) =>
        aki(ProvidersApi)
            .providersRadiusRetrieve({ id }, init)
            .then((p) => [p.certificate]),
};

/** Provider types that only work when an outpost serves them. */
const OutpostBackedProviders: ReadonlySet<string> = new Set([
    ModelEnum.AuthentikProvidersProxyProxyprovider,
    ModelEnum.AuthentikProvidersLdapLdapprovider,
    ModelEnum.AuthentikProvidersRadiusRadiusprovider,
    ModelEnum.AuthentikProvidersRacRacprovider,
]);

async function settle<T>(promise: Promise<T>): Promise<Loaded<T>> {
    try {
        return { status: "ok", value: await promise };
    } catch (error) {
        if (isCausedByAbortError(error)) throw error;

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
    const certificateRefs = provider ? ProviderCertificates[provider.metaModelName] : undefined;
    const outpostBacked = !!provider && OutpostBackedProviders.has(provider.metaModelName);

    const [bindings, refs, outposts, brandFlowUuid] = await Promise.all([
        settle(
            aki(PoliciesApi)
                .policiesBindingsList({ target: application.pbmUuid, pageSize: 100 }, init)
                .then((response) => response.results),
        ),
        provider && certificateRefs ? settle(certificateRefs(provider.pk, init)) : null,
        provider && outpostBacked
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

    const roles: [FlowRole, string | null | undefined][] = provider
        ? [
              ["authentication", provider.authenticationFlow],
              ["authorization", provider.authorizationFlow],
              ["invalidation", provider.invalidationFlow],
          ]
        : [];

    const [flows, brandAuthenticationFlow, certificates, outpostEntries] = await Promise.all([
        provider
            ? settle(
                  Promise.all(
                      roles.map(async ([role, uuid]): Promise<FlowSlot> => ({
                          role,
                          uuid: uuid || null,
                          flow: uuid ? await findFlow(uuid, init) : null,
                      })),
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

const BINDINGS_SHOWN = 5;

/**
 * The route a person takes to reach an application, with the issues that would stop them.
 */
@customElement("ak-application-summary")
export class AKApplicationSummary extends AKElement {
    public static styles = [PFButton, PFCard, Styles];

    @property({ attribute: false })
    public application: Application | null = null;

    /** Replaceable for stories and tests. */
    @property({ attribute: false })
    public loader: ApplicationSummaryLoader = loadApplicationSummary;

    protected task = new Task(this, {
        task: ([application, loader], { signal }) =>
            application ? loader(application, signal) : Promise.resolve(null),
        args: () => [this.application, this.loader] as const,
    });

    //#region Links

    protected get bindingsHref(): string {
        return toAdminInterface(`core/applications/${this.application?.slug}/policy-bindings`);
    }

    protected get outpostsLink(): TemplateResult {
        return html`<a href=${toAdminInterface("outpost/outposts")}
            >${msg("View outposts", { id: "applications.application-summary.outposts.action" })}</a
        >`;
    }

    protected get noProviderText(): string {
        return msg("No provider is attached, so nobody can sign in.", {
            id: "applications.application-summary.no-provider.description",
        });
    }

    //#endregion

    //#region Issues

    protected describeIssue(issue: Issue): [message: string, link?: TemplateResult] {
        const link = (path: string, label: string) =>
            html`<a href=${toAdminInterface(path)}>${label}</a>`;

        const outpostLink = (outpost: { pk: string; name: string }) =>
            link(`outpost/outposts/${outpost.pk}`, outpost.name);

        const certificatesLink = link(
            "crypto/certificates",
            msg("View certificates", {
                id: "applications.application-summary.issues.certificates.action",
            }),
        );

        // prettier-ignore
        const messages = {
            "all-bindings-disabled": () =>
                msg("All bindings are disabled, so everyone who can sign in can open this application.", {
                    id: "applications.application-summary.issues.all-bindings-disabled.description",
                }),
            "cert-expired": ({ name }: CertificateKeyPair, expiry: Date) =>
                msg(str`Certificate "${name}" expired ${formatElapsedTime(expiry)}.`, {
                    id: "applications.application-summary.issues.cert-expired.description",
                }),
            "cert-expiring": ({ name }: CertificateKeyPair, expiry: Date) =>
                msg(str`Certificate "${name}" expires ${formatElapsedTime(expiry)}.`, {
                    id: "applications.application-summary.issues.cert-expiring.description",
                }),
            "no-outpost": (providerType: string) =>
                msg(str`No outpost serves this ${providerType}.`, {
                    id: "applications.application-summary.issues.no-outpost.description",
                }),
            "outpost-offline": () =>
                msg("No outpost instance has connected.", {
                    id: "applications.application-summary.issues.outpost-offline.description",
                }),
            "outpost-outdated": (outpost: Outpost, { version, versionShould }: OutpostHealth) =>
                msg(str`Outpost "${outpost.name}" runs ${version}; expected ${versionShould}.`, {
                    id: "applications.application-summary.issues.outpost-outdated.description"
                }),
        };

        const outpostOfflineMessages = (offline: number, total: number) =>
            plural(offline, {
                one: (offline) =>
                    msg(str`${offline} of ${total} outposts hasn't connected.`, {
                        id: "applications.application-summary.issues.some-outposts-offline.description.one",
                    }),
                other: (offline) =>
                    msg(str`${offline} of ${total} outposts haven't connected.`, {
                        id: "applications.application-summary.issues.some-outposts-offline.description.other",
                    }),
            });

        const flowUnreadableMessage = msg("View provider", {
            id: "applications.application-summary.issues.provider.action",
        });

        const viewBindingsMessage = msg("View bindings", {
            id: "applications.application-summary.issues.bindings.action",
        });

        const bindingLink = () => html`<a href=${this.bindingsHref}>${viewBindingsMessage}</a>`;

        // prettier-ignore
        return match(issue)
            .returnType<[message: string, link?: TemplateResult]>()
            .with({ id: "all-bindings-disabled" },
                ({ id }) => [messages[id](), bindingLink()])
            .with({ id: P.union("cert-expired", "cert-expiring") },
                ({ id, keypair, expiry }) => [messages[id](keypair, expiry), certificatesLink])
            .with({ id: "flow-unreadable" },
                ({ role }) => [
                    this.flowUnreadableText(role),
                    link(`core/providers/${this.application?.provider}`, flowUnreadableMessage)])
            .with({ id: "no-provider" },
                () => [this.noProviderText])
            .with({ id: "no-outpost" },
                ({ id, providerType }) => [messages[id](providerType), this.outpostsLink])
            .with({ id: "outpost-offline" },
                ({ id, outpost }) => [messages[id](), outpostLink(outpost)])
            .with({ id: "outpost-outdated" },
                ({ id, outpost, health }) => [messages[id](outpost, health), outpostLink(outpost)])
            .with({ id: "some-outposts-offline" },
                ({ offline, total }) => [outpostOfflineMessages(offline, total), this.outpostsLink])
            .exhaustive();
    }

    // prettier-ignore
    protected flowUnreadableText(role: FlowRole): string {
        return match(role)
            .with("authentication", () =>
                msg("The authentication flow can't be found.", {
                    id: "applications.application-summary.issues.flow-unreadable.authentication.description",
                }))
            .with("authorization", () =>
                msg("The authorization flow can't be found.", {
                    id: "applications.application-summary.issues.flow-unreadable.authorization.description",
                }))
            .with("invalidation", () =>
                msg("The logout flow can't be found.", {
                    id: "applications.application-summary.issues.flow-unreadable.invalidation.description",
                }))
            .exhaustive();
    }

    protected renderIssues(application: Application, data: ApplicationSummaryData): TemplateResult {
        const { issues, incomplete } = describeApplicationIssues(application, data);
        const blocking = issues.filter((p) => IssueSeverities[p.id] === "blocking").length;
        const warnings = issues.length - blocking;

        const summary = blocking
            ? plural(blocking, {
                  one: (count) =>
                      msg(str`${count} issue blocks sign-in`, {
                          id: "applications.application-summary.issues.summary.blocking.one",
                      }),
                  other: (count) =>
                      msg(str`${count} issues block sign-in`, {
                          id: "applications.application-summary.issues.summary.blocking.other",
                      }),
              })
            : warnings
              ? plural(warnings, {
                    one: (count) =>
                        msg(str`${count} warning`, {
                            id: "applications.application-summary.issues.summary.warning.one",
                        }),
                    other: (count) =>
                        msg(str`${count} warnings`, {
                            id: "applications.application-summary.issues.summary.warning.other",
                        }),
                })
              : msg("No configuration issues detected. Use Check access to test a specific user.", {
                    id: "applications.application-summary.issues.summary.none",
                });

        return html`<div
            class="issues"
            data-severity=${blocking ? "blocking" : warnings ? "warning" : "none"}
        >
            <p class="summary"><strong>${summary}</strong></p>
            ${
                issues.length
                    ? html`<ul>
                          ${issues.map((issue) => {
                              const [message, link] = this.describeIssue(issue);
                              const isBlocking = IssueSeverities[issue.id] === "blocking";

                              return html`<li data-issue=${issue.id}>
                                  <ak-label compact status=${isBlocking ? "danger" : "warning"}
                                      >${
                                          isBlocking
                                              ? msg("Blocking", {
                                                    id: "applications.application-summary.issues.severity.blocking.label",
                                                })
                                              : msg("Warning", {
                                                    id: "applications.application-summary.issues.severity.warning.label",
                                                })
                                      }</ak-label
                                  >
                                  ${message} ${link ?? nothing}
                              </li>`;
                          })}
                      </ul>`
                    : nothing
            }
            ${
                incomplete
                    ? html`<p class="incomplete">
                          ${msg("Some checks couldn't run.", {
                              id: "applications.application-summary.issues.incomplete.description",
                          })}
                      </p>`
                    : nothing
            }
        </div>`;
    }

    //#endregion

    //#region Steps

    protected renderLoaded<T>(
        loaded: Loaded<T>,
        messages: { forbidden: string; error: string },
        render: (value: T) => unknown,
    ): unknown {
        // prettier-ignore
        return match(loaded)
            .with({ status: "ok" }, ({ value }) => render(value))
            .with({ status: "forbidden" },
                () => html`<p class="muted" data-state="forbidden">${messages.forbidden}</p>`)
            .with(
                { status: "error" },
                ({ error }) =>
                    html`<p class="muted" data-state="error">
                        ${messages.error} ${pluckErrorDetail(error)}
                    </p>`,
            ).exhaustive();
    }

    protected renderStep(id: string, index: number, title: string, body: unknown): TemplateResult {
        return html`<li class="step" data-step=${id}>
            <h3>
                <span class="index">${index}</span>
                ${title}
            </h3>
            ${body}
        </li>`;
    }

    protected renderBinding(binding: PolicyBinding): unknown {
        const { negate } = binding;

        if (binding.groupObj) {
            const link = html`<a href=${toAdminInterface(`identity/groups/${binding.groupObj.pk}`)}
                >${binding.groupObj.name}</a
            >`;

            return negate
                ? msg(html`Not in group ${link}`, {
                      id: "applications.application-summary.who.binding.group.negated",
                  })
                : msg(html`Group ${link}`, {
                      id: "applications.application-summary.who.binding.group",
                  });
        }

        if (binding.userObj) {
            const link = html`<a href=${toAdminInterface(`identity/users/${binding.userObj.pk}`)}
                >${binding.userObj.username}</a
            >`;

            return negate
                ? msg(html`Not user ${link}`, {
                      id: "applications.application-summary.who.binding.user.negated",
                  })
                : msg(html`User ${link}`, {
                      id: "applications.application-summary.who.binding.user",
                  });
        }

        // Policies have no detail page; link the list.
        const link = html`<a href=${toAdminInterface("policy/policies")}
            >${binding.policyObj?.name ?? binding.policy}</a
        >`;

        return negate
            ? msg(html`Fails policy ${link}`, {
                  id: "applications.application-summary.who.binding.policy.negated",
              })
            : msg(html`Policy ${link}`, {
                  id: "applications.application-summary.who.binding.policy",
              });
    }

    protected renderWho(application: Application, data: ApplicationSummaryData): TemplateResult {
        const body = this.renderLoaded(
            data.bindings,
            {
                forbidden: msg("You don't have permission to view policy bindings.", {
                    id: "applications.application-summary.who.forbidden",
                }),
                error: msg("Couldn't load policy bindings.", {
                    id: "applications.application-summary.who.error",
                }),
            },
            (bindings) => {
                const enabled = bindings.filter(isBindingEnabled);
                const disabled = bindings.length - enabled.length;
                const all = application.policyEngineMode === PolicyEngineMode.All;
                const hidden = enabled.length - BINDINGS_SHOWN;

                const summary = !enabled.length
                    ? msg("Everyone who can sign in.", {
                          id: "applications.application-summary.who.summary.everyone",
                      })
                    : all
                      ? plural(enabled.length, {
                            one: (count) =>
                                msg(str`People who pass ${count} binding`, {
                                    id: "applications.application-summary.who.summary.all.one",
                                }),
                            other: (count) =>
                                msg(str`People who pass all ${count} bindings`, {
                                    id: "applications.application-summary.who.summary.all.other",
                                }),
                        })
                      : plural(enabled.length, {
                            one: (count) =>
                                msg(str`People who pass ${count} binding`, {
                                    id: "applications.application-summary.who.summary.any.one",
                                }),
                            other: (count) =>
                                msg(str`People who pass any of ${count} bindings`, {
                                    id: "applications.application-summary.who.summary.any.other",
                                }),
                        });

                return html`<p>${summary}</p>
                    ${
                        enabled.length
                            ? html`<ul>
                                  ${enabled
                                      .slice(0, BINDINGS_SHOWN)
                                      .map(
                                          (binding) =>
                                              html`<li>${this.renderBinding(binding)}</li>`,
                                      )}
                              </ul>`
                            : nothing
                    }
                    ${
                        hidden > 0
                            ? html`<p>
                                  <a href=${this.bindingsHref}
                                      >${plural(hidden, {
                                          other: (count) =>
                                              msg(str`and ${count} more`, {
                                                  id: "applications.application-summary.who.more.other",
                                              }),
                                      })}</a
                                  >
                              </p>`
                            : nothing
                    }
                    ${
                        disabled
                            ? html`<p class="muted">
                                  ${plural(disabled, {
                                      one: (count) =>
                                          msg(str`${count} disabled binding not shown.`, {
                                              id: "applications.application-summary.who.disabled.one",
                                          }),
                                      other: (count) =>
                                          msg(str`${count} disabled bindings not shown.`, {
                                              id: "applications.application-summary.who.disabled.other",
                                          }),
                                  })}
                                  <a href=${this.bindingsHref}
                                      >${msg("All bindings", {
                                          id: "applications.application-summary.who.all-bindings.label",
                                      })}</a
                                  >
                              </p>`
                            : nothing
                    }`;
            },
        );

        return this.renderStep(
            "who",
            1,
            msg("Who can access", { id: "applications.application-summary.who.heading" }),
            body,
        );
    }

    protected renderFlowLink(flow: Flow): TemplateResult {
        return html`<a href=${toAdminInterface(`flow/flows/${flow.slug}`)}>${flow.name}</a>`;
    }

    protected renderFlowSlot(slot: FlowSlot, data: ApplicationSummaryData): unknown {
        if (slot.flow) return this.renderFlowLink(slot.flow);

        if (slot.uuid) {
            return msg("Not found", { id: "applications.application-summary.how.flow.not-found" });
        }

        if (slot.role !== "authentication") {
            return msg("None", { id: "applications.application-summary.how.flow.none" });
        }

        const brandDefault = msg("Brand default (varies by domain)", {
            id: "applications.application-summary.how.flow.brand-default",
        });

        const brandFlow = data.brandAuthenticationFlow;

        if (brandFlow?.status !== "ok" || !brandFlow.value) return brandDefault;

        return html`${brandDefault}
            <div class="muted">
                ${msg(html`Current: ${this.renderFlowLink(brandFlow.value)}`, {
                    id: "applications.application-summary.how.flow.default-brand",
                })}
            </div>`;
    }

    protected renderHow(data: ApplicationSummaryData): TemplateResult {
        const labels: Record<FlowRole, string> = {
            authentication: msg("Authentication Flow", {
                id: "applications.application-summary.how.authentication.label",
            }),
            authorization: msg("Authorization Flow", {
                id: "applications.application-summary.how.authorization.label",
            }),
            invalidation: msg("Logout Flow", {
                id: "applications.application-summary.how.invalidation.label",
            }),
        };

        const body = data.flows
            ? this.renderLoaded(
                  data.flows,
                  {
                      forbidden: msg("You don't have permission to view flows.", {
                          id: "applications.application-summary.how.forbidden",
                      }),
                      error: msg("Couldn't load flows.", {
                          id: "applications.application-summary.how.error",
                      }),
                  },
                  (slots) =>
                      html`<dl>
                          ${slots.map(
                              (slot) =>
                                  html`<div>
                                      <dt>${labels[slot.role]}</dt>
                                      <dd>${this.renderFlowSlot(slot, data)}</dd>
                                  </div>`,
                          )}
                      </dl>`,
              )
            : html`<p class="muted">
                  ${msg("Depends on the provider.", {
                      id: "applications.application-summary.how.no-provider",
                  })}
              </p>`;

        return this.renderStep(
            "how",
            2,
            msg("Flows used", { id: "applications.application-summary.how.heading" }),
            body,
        );
    }

    protected renderCertificate(keypair: CertificateKeyPair, now: Date): TemplateResult {
        if (!keypair.certExpiry) {
            return html`<ak-label compact status="neutral">${keypair.name}</ak-label>`;
        }

        const state = certificateState(keypair.certExpiry, now);
        const relative = formatElapsedTime(keypair.certExpiry, now);
        const status = { expired: "danger", expiring: "warning", valid: "success" }[state];

        return html`<ak-label compact status=${status}
            >${
                state === "expired"
                    ? msg(str`${keypair.name} expired ${relative}`, {
                          id: "applications.application-summary.protocol.certificate.expired",
                      })
                    : msg(str`${keypair.name} expires ${relative}`, {
                          id: "applications.application-summary.protocol.certificate.expires",
                      })
            }</ak-label
        >`;
    }

    protected renderProtocol(
        application: Application,
        data: ApplicationSummaryData,
    ): TemplateResult {
        const provider = application.providerObj;
        const now = new Date();
        const backchannel = application.backchannelProvidersObj ?? [];

        const body = provider
            ? html`<p>
                      <a href=${toAdminInterface(`core/providers/${provider.pk}`)}
                          >${provider.name}</a
                      >
                      <span class="muted">(${provider.verboseName})</span>
                  </p>
                  ${
                      data.certificates
                          ? this.renderLoaded(
                                data.certificates,
                                {
                                    forbidden: msg(
                                        "You don't have permission to view certificates.",
                                        {
                                            id: "applications.application-summary.protocol.certificates.forbidden",
                                        },
                                    ),
                                    error: msg("Couldn't load certificates.", {
                                        id: "applications.application-summary.protocol.certificates.error",
                                    }),
                                },
                                (keypairs) =>
                                    keypairs.length
                                        ? html`<div class="labels">
                                              ${keypairs.map((kp) => this.renderCertificate(kp, now))}
                                          </div>`
                                        : nothing,
                            )
                          : nothing
                  }
                  ${
                      backchannel.length
                          ? html`<div class="muted">
                                ${msg("Backchannel providers", {
                                    id: "applications.application-summary.protocol.backchannel.label",
                                })}
                                <ul>
                                    ${backchannel.map(
                                        (p) =>
                                            html`<li>
                                                <a
                                                    href=${toAdminInterface(`core/providers/${p.pk}`)}
                                                    >${p.name}</a
                                                >
                                            </li>`,
                                    )}
                                </ul>
                            </div>`
                          : nothing
                  }`
            : html`<p class="blocking">
                      <strong>${this.noProviderText}</strong>
                  </p>
                  <button
                      class="pf-c-button pf-m-primary"
                      ${modalInvoker(ApplicationForm, { instancePk: application.slug })}
                  >
                      ${msg("Edit application", {
                          id: "applications.application-summary.protocol.edit.label",
                      })}
                  </button>`;

        return this.renderStep(
            "protocol",
            3,
            msg("Provider used", { id: "applications.application-summary.protocol.heading" }),
            body,
        );
    }

    protected renderOutpostHealth({ health }: OutpostEntry): TemplateResult {
        // Same wording as ak-outpost-health-simple, so existing translations carry over.
        if (!health.length) return html`<ak-label compact>${msg("Not available")}</ak-label>`;

        const outdated = health.find((h) => h.versionOutdated);

        if (outdated) {
            return html`<ak-label compact status="danger"
                >${msg(str`${outdated.version}, should be ${outdated.versionShould}`)}</ak-label
            >`;
        }

        const { lastSeen } = health[0];

        return html`<ak-label compact status="success"
            >${msg(
                str`Last seen: ${formatElapsedTime(lastSeen)} (${lastSeen.toLocaleTimeString()})`,
            )}</ak-label
        >`;
    }

    protected renderServedBy(outposts: Loaded<OutpostEntry[]>): TemplateResult {
        const body = this.renderLoaded(
            outposts,
            {
                forbidden: msg("You don't have permission to view outposts.", {
                    id: "applications.application-summary.served-by.forbidden",
                }),
                error: msg("Couldn't load outposts.", {
                    id: "applications.application-summary.served-by.error",
                }),
            },
            (entries) =>
                entries.length
                    ? html`<ul>
                          ${entries.map(
                              (entry) =>
                                  html`<li>
                                      <a
                                          href=${toAdminInterface(
                                              `outpost/outposts/${entry.outpost.pk}`,
                                          )}
                                          >${entry.outpost.name}</a
                                      >
                                      <span class="muted">${entry.outpost.type}</span>
                                      <div>${this.renderOutpostHealth(entry)}</div>
                                  </li>`,
                          )}
                      </ul>`
                    : html`<p class="blocking">
                              <strong
                                  >${msg("No outpost", {
                                      id: "applications.application-summary.served-by.none.label",
                                  })}</strong
                              >
                          </p>
                          <p class="muted">
                              ${msg("This provider needs an outpost before anyone can reach it.", {
                                  id: "applications.application-summary.served-by.none.description",
                              })}
                              ${this.outpostsLink}
                          </p>`,
        );

        return this.renderStep(
            "served-by",
            4,
            msg("Outpost used", { id: "applications.application-summary.served-by.heading" }),
            body,
        );
    }

    //#endregion

    // Carried over from the Related card: these keep their hashed ids so translations survive.
    protected renderToolbar(application: Application): TemplateResult {
        return html`<div class="toolbar">
            <button
                class="pf-c-button pf-m-secondary"
                ${modalInvoker(ApplicationForm, { instancePk: application.slug })}
            >
                ${msg("Edit")}
            </button>
            <button
                class="pf-c-button pf-m-secondary"
                ${modalInvoker(ApplicationCheckAccessForm, { application }, { closedBy: "closerequest" })}
            >
                ${msg("Check access")}
            </button>
            ${
                application.launchUrl
                    ? html`<a
                          target="_blank"
                          rel="noopener noreferrer"
                          href=${application.launchUrl}
                          class="pf-c-button pf-m-secondary"
                      >
                          ${msg("Launch")}
                      </a>`
                    : nothing
            }
        </div>`;
    }

    protected override render() {
        const application = this.application;

        if (!application) return nothing;

        return html`<section
            class="pf-c-card"
            aria-labelledby="application-summary-heading"
            aria-busy=${this.task.status === TaskStatus.PENDING ? "true" : "false"}
        >
            <div class="pf-c-card__header">
                <h2 id="application-summary-heading" class="pf-c-card__title">
                    ${msg("Application Access Summary", {
                        id: "applications.application-summary.heading",
                    })}
                </h2>
                ${this.renderToolbar(application)}
            </div>
            <div class="pf-c-card__body">
                ${this.task.render({
                    pending: () => html`<ak-empty-state default-label></ak-empty-state>`,
                    error: (error) =>
                        html`<ak-empty-state icon="fa-ban">
                            <span
                                >${msg("Couldn't load the access path.", {
                                    id: "applications.application-summary.error",
                                })}</span
                            >
                            <div slot="body">${pluckErrorDetail(error)}</div>
                        </ak-empty-state>`,
                    complete: (data) =>
                        data
                            ? html`${this.renderIssues(application, data)}
                                  <ol class="path">
                                      ${this.renderWho(application, data)} ${this.renderHow(data)}
                                      ${this.renderProtocol(application, data)}
                                      ${data.outposts ? this.renderServedBy(data.outposts) : nothing}
                                  </ol>`
                            : nothing,
                })}
            </div>
        </section>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-summary": AKApplicationSummary;
    }
}
