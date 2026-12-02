import "#elements/Divider";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFEmptyState from "@patternfly/patternfly/components/EmptyState/empty-state.css";
import PFProgressStepper from "@patternfly/patternfly/components/ProgressStepper/progress-stepper.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";
import PFBullseye from "@patternfly/patternfly/layouts/Bullseye/bullseye.css";

import { aki } from "#common/api/client";
import { parseAPIResponseError } from "#common/errors/network";
import { AKRefreshEvent } from "#common/events";

import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { toAdminInterface } from "#elements/router/core/interfaces";
import { SlottedTemplateResult } from "#elements/types";

import { WizardNavigationEvent } from "#components/ak-wizard/events";
import { type WizardButton } from "#components/ak-wizard/shared";

import { ApplicationWizardStep } from "#admin/applications/wizard/ApplicationWizardStep";
import {
    isApplicationTransactionValidationError,
    OneOfProvider,
    type ProviderModelEnum,
} from "#admin/applications/wizard/steps/providers/shared";
import { providerRenderers } from "#admin/applications/wizard/steps/SubmitStepOverviewRenderers";

import {
    type ApplicationRequest,
    ApplicationRequestToJSON,
    type Blueprint,
    type BlueprintEntry,
    type BlueprintImportResult,
    CoreApi,
    GoogleWorkspaceProviderRequestToJSON,
    instanceOfValidationError,
    type KeyKeyof,
    LDAPProviderRequestToJSON,
    ManagedApi,
    MicrosoftEntraProviderRequestToJSON,
    ModelEnum,
    OAuth2ProviderRequestToJSON,
    PoliciesApi,
    type PolicyBinding,
    type PolicyBindingRequest,
    PolicyBindingRequestToJSON,
    ProvidersApi,
    type ProvidersSamlImportMetadataCreateRequest,
    ProxyMode,
    type ProxyProviderRequest,
    ProxyProviderRequestToJSON,
    RACProviderRequestToJSON,
    RadiusProviderRequestToJSON,
    SAMLProviderRequestToJSON,
    SCIMProviderRequestToJSON,
    SSFProviderRequestToJSON,
    WSFederationProviderRequestToJSON,
} from "@goauthentik/api";

import { match, P } from "ts-pattern";

import { msg } from "@lit/localize";
import { css, html } from "lit";
import { customElement, state } from "lit/decorators.js";

const _submitStates = ["reviewing", "running", "submitted"] as const;

type SubmitStates = (typeof _submitStates)[number];

const providerMap: Map<string, ProviderModelEnum> = Object.values(ModelEnum)
    .filter((value): value is ProviderModelEnum => {
        return value.startsWith("authentik_providers_") && value.endsWith("provider");
    })
    .reduce((acc: Map<string, ProviderModelEnum>, value) => {
        const key = value.split(".")[1];
        acc.set(key, value);

        return acc;
    }, new Map());

type NonEmptyArray<T> = [T, ...T[]];

function isNotEmpty<T>(arr: T[] | undefined): arr is NonEmptyArray<T> {
    return Array.isArray(arr) && arr.length > 0;
}

// Providers that only work once they are assigned to an outpost.
const outpostProviderModels: ReadonlySet<string> = new Set([
    "proxyprovider",
    "ldapprovider",
    "radiusprovider",
    "racprovider",
]);

/**
 * Converts each provider's request into the snake_case JSON a blueprint expects.
 */
const providerToJSON: Record<ProviderModelEnum, (value: never) => unknown> = {
    [ModelEnum.AuthentikProvidersGoogleWorkspaceGoogleworkspaceprovider]:
        GoogleWorkspaceProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersLdapLdapprovider]: LDAPProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersMicrosoftEntraMicrosoftentraprovider]:
        MicrosoftEntraProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersOauth2Oauth2provider]: OAuth2ProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersProxyProxyprovider]: ProxyProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersRacRacprovider]: RACProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersRadiusRadiusprovider]: RadiusProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersSamlSamlprovider]: SAMLProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersScimScimprovider]: SCIMProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersSsfSsfprovider]: SSFProviderRequestToJSON,
    [ModelEnum.AuthentikProvidersWsFederationWsfederationprovider]:
        WSFederationProviderRequestToJSON,
};

const keyOf = (ref: string): KeyKeyof => ({ $type: "keyof", ref });

const cleanApplication = (app: Partial<ApplicationRequest>): ApplicationRequest => ({
    name: "",
    slug: "",
    ...app,
});

const cleanBinding = (binding: PolicyBinding): Omit<PolicyBindingRequest, "target"> => ({
    policy: binding.policy,
    group: binding.group,
    user: binding.user,
    negate: binding.negate,
    enabled: binding.enabled,
    dryRun: binding.dryRun,
    order: binding.order,
    timeout: binding.timeout,
    failureResult: binding.failureResult,
});

@customElement("ak-application-wizard-submit-step")
export class ApplicationWizardSubmitStep extends ApplicationWizardStep {
    static styles = [
        ...ApplicationWizardStep.styles,
        PFBullseye,
        PFEmptyState,
        PFTitle,
        PFProgressStepper,
        PFDescriptionList,
        css`
            .ak-wizard-main-content .pf-c-title {
                padding-bottom: var(--pf-global--spacer--md);
                padding-top: var(--pf-global--spacer--md);
            }
        `,
    ];

    public override label = msg("Review and Submit Application");

    @state()
    protected state: SubmitStates = "reviewing";

    @state()
    protected createdProviderPk: number | null = null;

    async sendSAMLMetadataImport() {
        const providerData = this.wizard.provider as ProvidersSamlImportMetadataCreateRequest;
        const providersApi = aki(ProvidersApi);
        const coreApi = aki(CoreApi);
        const policiesApi = aki(PoliciesApi);

        try {
            // Step 1: Import SAML metadata to create the provider
            const createdProvider = await providersApi.providersSamlImportMetadataCreate({
                file: providerData.file,
                name: providerData.name,
                authorizationFlow: providerData.authorizationFlow || "",
                invalidationFlow: providerData.invalidationFlow || "",
            });

            // Step 2: Create the application linked to the provider
            const appData = cleanApplication(this.wizard.app);
            appData.provider = createdProvider.pk;

            const createdApp = await coreApi.coreApplicationsCreate({
                applicationRequest: appData,
            });

            // Step 3: Create policy bindings
            for (const binding of this.wizard.bindings ?? []) {
                const bindingData = cleanBinding(binding);

                await policiesApi.policiesBindingsCreate({
                    policyBindingRequest: {
                        ...bindingData,
                        target: createdApp.pk,
                    },
                });
            }

            this.dispatchEvent(new AKRefreshEvent());
            this.createdProviderPk = createdProvider.pk;
            this.state = "submitted";
        } catch (error) {
            const parsedError = await parseAPIResponseError(error);

            if (!instanceOfValidationError(parsedError)) {
                showAPIErrorMessage(parsedError);
                this.state = "reviewing";

                return;
            }

            this.dispatchEvents({ update: { errors: parsedError } });
            this.state = "reviewing";
        }
    }

    async send() {
        const app = this.wizard.app;
        const provider = this.wizard.provider;

        if (!app) {
            throw new Error("Reached the submit state without the application initialized");
        }

        if (!provider) {
            throw new Error("Reached the submit state without the provider initialized");
        }

        this.state = "running";

        // Special case for SAML metadata import - use a two-step process
        if (this.wizard.providerModel === "samlproviderimportmodel") {
            return this.sendSAMLMetadataImport();
        }

        // Stringly-based API. Not the best, but it works. Just be aware that it is
        // stringly-based.

        const providerModel = providerMap.get(this.wizard.providerModel);

        if (!providerModel) {
            throw new TypeError("Unrecognized provider model: " + this.wizard.providerModel);
        }

        // Special case for the Proxy provider.
        if (this.wizard.providerModel === "proxyprovider") {
            const proxyProviderRequest = provider as ProxyProviderRequest;
            proxyProviderRequest.mode = this.wizard.proxyMode;

            if (proxyProviderRequest.mode !== ProxyMode.ForwardDomain) {
                proxyProviderRequest.cookieDomain = "";
            }
        }

        const request: Blueprint = {
            version: 1,
            entries: [
                {
                    model: providerModel,
                    state: "must_created",
                    id: "provider",
                    identifiers: { name: provider.name },
                    attrs: providerToJSON[providerModel](provider as never),
                } as BlueprintEntry,
                {
                    model: "authentik_core.application",
                    state: "must_created",
                    id: "app",
                    identifiers: { slug: app.slug },
                    attrs: {
                        ...ApplicationRequestToJSON(cleanApplication(app)),
                        provider: keyOf("provider"),
                    },
                },
                ...(this.wizard.bindings ?? []).map(
                    (binding): BlueprintEntry => ({
                        model: "authentik_policies.policybinding",
                        state: "must_created",
                        identifiers: {
                            ...PolicyBindingRequestToJSON({ ...cleanBinding(binding), target: "" }),
                            target: keyOf("app"),
                        },
                    }),
                ),
            ],
        };

        return aki(ManagedApi)
            .managedBlueprintsImportJsonCreate({
                requestBody: request,
            })
            .then(async (response: BlueprintImportResult) => {
                if (!response.imported) {
                    throw new Error(
                        response.logs.map((log) => log.event).join("\n") ||
                            msg("Failed to create application."),
                    );
                }

                this.dispatchEvent(new AKRefreshEvent());

                // The import response doesn't include the provider, so look it up.
                // Failing here only hides the link; the application is already saved.
                const createdApp = await aki(CoreApi)
                    .coreApplicationsRetrieve({ slug: cleanApplication(app).slug })
                    .catch(() => null);

                this.createdProviderPk = createdApp?.provider ?? null;
                this.state = "submitted";
            })

            .catch(async (error) => {
                const parsedError = await parseAPIResponseError(error);

                if (!instanceOfValidationError(parsedError)) {
                    showAPIErrorMessage(parsedError);

                    return;
                }

                if (isApplicationTransactionValidationError(parsedError)) {
                    // THIS is a really gross special case; if the user is duplicating the name of an existing provider, the error appears on the `app` (!) error object.
                    // We have to move that to the `provider.name` error field so it shows up in the right place.
                    if (Array.isArray(parsedError.app?.provider)) {
                        const providerError = parsedError.app.provider;

                        parsedError.provider = {
                            ...parsedError.provider,
                            name: providerError,
                        };

                        delete parsedError.app.provider;

                        if (Object.keys(parsedError.app).length === 0) {
                            delete parsedError.app;
                        }
                    }
                }

                this.dispatchEvents({ update: { errors: parsedError } });
                this.state = "reviewing";
            });
    }

    public override handleButton(button: WizardButton) {
        match([button.kind, this.state])
            .with([P.union("back", "cancel"), P._], () => {
                super.handleButton(button);
            })
            .with(["close", "submitted"], () => {
                super.handleButton(button);
            })
            .with(["next", "reviewing"], () => {
                this.send();
            })
            .with([P._, "running"], () => {
                throw new Error("No buttons should be showing when running submit phase");
            })
            .otherwise(() => {
                throw new Error(
                    `Submit step received incoherent button/state combination: ${[button.kind, state]}`,
                );
            });
    }

    protected get buttons(): WizardButton[] {
        return match(this.state)
            .with("submitted", () => {
                return [
                    { kind: "close" },
                    { kind: "finish", destination: "close" },
                ] satisfies WizardButton[];
            })
            .with("reviewing", () => {
                return [
                    { kind: "cancel" },
                    { kind: "back", destination: "bindings" },
                    { kind: "next", label: msg("Create Application"), destination: "here" },
                ] satisfies WizardButton[];
            })
            .with("running", () => [])
            .exhaustive();
    }

    renderInfo(
        state: string,
        label: string,
        icon: string,
        extraInfo: SlottedTemplateResult = null,
    ) {
        return html`<div data-ouid-component-state=${this.state} class="ak-wizard-main-content">
            <div class="pf-l-bullseye">
                <div class="pf-c-empty-state pf-m-lg">
                    <div class="pf-c-empty-state__content">
                        <i class="fas ${icon} pf-c-empty-state__icon" aria-hidden="true"></i>
                        <h1 data-ouia-commit-state=${state} class="pf-c-title pf-m-lg">${label}</h1>
                        ${extraInfo}
                    </div>
                </div>
            </div>
        </div>`;
    }

    renderNextSteps() {
        const needsOutpost = outpostProviderModels.has(this.wizard.providerModel);

        return html`${
                needsOutpost
                    ? html`<div class="pf-c-empty-state__body">
                          ${msg(
                              "This provider must be assigned to an outpost before users can access the application.",
                              { id: "application.wizard.next-steps.outpost.description" },
                          )}
                      </div>`
                    : null
            }
            <div class="pf-c-empty-state__primary">
                ${
                    typeof this.createdProviderPk === "number"
                        ? html`<a
                              class="pf-c-button pf-m-primary"
                              href=${toAdminInterface(`core/providers/${this.createdProviderPk}`)}
                              >${msg("View Provider", {
                                  id: "application.wizard.next-steps.view-provider.label",
                              })}</a
                          >`
                        : null
                }
                ${
                    needsOutpost
                        ? html`<a
                              class="pf-c-button pf-m-secondary"
                              href=${toAdminInterface("outpost/outposts")}
                              >${msg("Go to Outposts", {
                                  id: "application.wizard.next-steps.outposts.label",
                              })}</a
                          >`
                        : null
                }
            </div>`;
    }

    renderError() {
        const { errors } = this.wizard;

        if (Object.keys(errors).length === 0) return null;

        return html` <ak-divider></ak-divider>
            ${match(errors)
                .with(
                    { app: P.nonNullable },
                    () =>
                        html`<p>${msg("There was an error in the application.")}</p>
                            <p>
                                <a @click=${WizardNavigationEvent.toListener(this, "application")}>
                                    ${msg("Review the application.")}
                                </a>
                            </p>`,
                )
                .with(
                    { provider: P.nonNullable },
                    () =>
                        html`<p>${msg("There was an error in the provider.")}</p>
                            <p>
                                <a @click=${WizardNavigationEvent.toListener(this, "provider")}
                                    >${msg("Review the provider.")}</a
                                >
                            </p>`,
                )
                .with(
                    { detail: P.nonNullable },
                    () =>
                        html`<p>
                            ${msg(
                                "There was an error. Please go back and review the application.",
                            )}:
                            ${errors.detail}
                        </p>`,
                )
                .with(
                    {
                        nonFieldErrors: P.when(isNotEmpty),
                    },
                    () =>
                        html`<p>${msg("There was an error:")}:</p>
                            <ul>
                                ${(errors.nonFieldErrors ?? []).map(
                                    (reason) => html`<li>${reason}</li>`,
                                )}
                            </ul>
                            <p>${msg("Please go back and review the application.")}</p>`,
                )
                .otherwise(
                    () =>
                        html`<p>
                            ${msg(
                                "There was an error creating the application, but no error message was sent. Please review the server logs.",
                            )}
                        </p>`,
                )}`;
    }

    renderReview(app: Partial<ApplicationRequest>, provider: OneOfProvider) {
        const renderer = providerRenderers.get(this.wizard.providerModel);

        if (!renderer) {
            throw new Error(
                `Provider ${this.wizard.providerModel ?? "-- undefined --"} has no summary renderer.`,
            );
        }

        const metaLaunchUrl = app.metaLaunchUrl?.trim();

        return html`<h2 class="pf-c-wizard__main-title">
                    ${msg("Review the Application and Provider")}
                </h2>
                <fieldset class="ak-c-fieldset" name="application-details">
                    <legend>${msg("Application Details")}</legend>
                    <dl class="pf-c-description-list">
                        <div class="pf-c-description-list__group">
                            <dt class="pf-c-description-list__term">${msg("Application Name")}</dt>
                            <dt class="pf-c-description-list__description">${app.name}</dt>
                        </div>
                        <div class="pf-c-description-list__group">
                            <dt class="pf-c-description-list__term">${msg("Group")}</dt>
                            <dt class="pf-c-description-list__description">
                                ${app.group || msg("-")}
                            </dt>
                        </div>
                        <div class="pf-c-description-list__group">
                            <dt class="pf-c-description-list__term">
                                ${msg("Policy engine mode")}
                            </dt>
                            <dt class="pf-c-description-list__description">
                                ${app.policyEngineMode?.toUpperCase()}
                            </dt>
                        </div>
                        ${
                            metaLaunchUrl
                                ? html`<div class="pf-c-description-list__group">
                                      <dt class="pf-c-description-list__term">
                                          ${msg("Launch URL")}
                                      </dt>
                                      <dt class="pf-c-description-list__description">
                                          ${metaLaunchUrl}
                                      </dt>
                                  </div>`
                                : null
                        }
                    </dl>
                </fieldset>

                ${
                    renderer
                        ? html`<fieldset class="ak-c-fieldset" name="provider-details">
                              <legend>${msg("Provider Details")}</legend>
                              ${renderer(provider)}
                          </fieldset>`
                        : null
                }
            </div>
        `;
    }

    renderMain() {
        const app = this.wizard.app;
        const provider = this.wizard.provider;

        if (!(this.wizard && app && provider)) {
            throw new Error("Submit step received uninitialized wizard context");
        }

        // An empty object is truthy, an empty array is falsey. *WAT JavaScript*.
        const keys = Object.keys(this.wizard.errors);

        return match([this.state, keys])
            .with(["submitted", P._], () =>
                this.renderInfo(
                    "success",
                    msg("Your application has been saved"),
                    "fa-check-circle pf-m-success",
                    this.renderNextSteps(),
                ),
            )
            .with(["running", P._], () =>
                this.renderInfo(
                    "running",
                    msg("Saving application..."),
                    "fas fa-spinner fa-spin pf-m-info",
                ),
            )
            .with(["reviewing", []], () => this.renderReview(app, provider))
            .with(["reviewing", [P.any, ...P.array()]], () =>
                this.renderInfo(
                    "error",
                    msg("authentik was unable to complete this process."),
                    "fa-times-circle pf-m-danger",
                    this.renderError(),
                ),
            )
            .exhaustive();
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-wizard-submit-step": ApplicationWizardSubmitStep;
    }
}
