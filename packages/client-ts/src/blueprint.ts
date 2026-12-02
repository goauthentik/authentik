export type BlueprintEntry =
    | {
          model: "authentik_blueprints.blueprintinstance";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikBlueprintsBlueprintinstancePermissions;
          attrs?: ModelAuthentikBlueprintsBlueprintinstance;
          identifiers: ModelAuthentikBlueprintsBlueprintinstance;
          [k: string]: unknown;
      }
    | {
          model: "authentik_blueprints.metaapplyblueprint";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikBlueprintsMetaapplyblueprintPermissions;
          attrs?: ModelAuthentikBlueprintsMetaapplyblueprint;
          [k: string]: unknown;
      }
    | {
          model: "authentik_brands.brand";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikBrandsBrandPermissions;
          attrs?: ModelAuthentikBrandsBrand;
          identifiers: ModelAuthentikBrandsBrand;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.actor";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreActorPermissions;
          attrs?: ModelAuthentikCoreActor;
          identifiers: ModelAuthentikCoreActor;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.application";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreApplicationPermissions;
          attrs?: ModelAuthentikCoreApplication;
          identifiers: ModelAuthentikCoreApplication;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.applicationentitlement";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreApplicationentitlementPermissions;
          attrs?: ModelAuthentikCoreApplicationentitlement;
          identifiers: ModelAuthentikCoreApplicationentitlement;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.group";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreGroupPermissions;
          attrs?: ModelAuthentikCoreGroup;
          identifiers: ModelAuthentikCoreGroup;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.objectattribute";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreObjectattributePermissions;
          attrs?: ModelAuthentikCoreObjectattribute;
          identifiers: ModelAuthentikCoreObjectattribute;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.token";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreTokenPermissions;
          attrs?: ModelAuthentikCoreToken;
          identifiers: ModelAuthentikCoreToken;
          [k: string]: unknown;
      }
    | {
          model: "authentik_core.user";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCoreUserPermissions;
          attrs?: ModelAuthentikCoreUser;
          identifiers: ModelAuthentikCoreUser;
          [k: string]: unknown;
      }
    | {
          model: "authentik_crypto.certificatekeypair";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikCryptoCertificatekeypairPermissions;
          attrs?: ModelAuthentikCryptoCertificatekeypair;
          identifiers: ModelAuthentikCryptoCertificatekeypair;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_agent.agentconnector";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsAgentAgentconnectorPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsAgentAgentconnector;
          identifiers: ModelAuthentikEndpointsConnectorsAgentAgentconnector;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_agent.agentdeviceuserbinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsAgentAgentdeviceuserbindingPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsAgentAgentdeviceuserbinding;
          identifiers: ModelAuthentikEndpointsConnectorsAgentAgentdeviceuserbinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_agent.enrollmenttoken";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsAgentEnrollmenttokenPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsAgentEnrollmenttoken;
          identifiers: ModelAuthentikEndpointsConnectorsAgentEnrollmenttoken;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints.deviceaccessgroup";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsDeviceaccessgroupPermissions;
          attrs?: ModelAuthentikEndpointsDeviceaccessgroup;
          identifiers: ModelAuthentikEndpointsDeviceaccessgroup;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints.deviceuserbinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsDeviceuserbindingPermissions;
          attrs?: ModelAuthentikEndpointsDeviceuserbinding;
          identifiers: ModelAuthentikEndpointsDeviceuserbinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints.endpointstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsEndpointstagePermissions;
          attrs?: ModelAuthentikEndpointsEndpointstage;
          identifiers: ModelAuthentikEndpointsEndpointstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_agents.agent";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikAgentsAgentPermissions;
          attrs?: ModelAuthentikAgentsAgent;
          identifiers: ModelAuthentikAgentsAgent;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_fleet.fleetconnector";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsFleetFleetconnectorPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsFleetFleetconnector;
          identifiers: ModelAuthentikEndpointsConnectorsFleetFleetconnector;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_google_chrome.googlechromeconnector";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsGoogleChromeGooglechromeconnectorPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsGoogleChromeGooglechromeconnector;
          identifiers: ModelAuthentikEndpointsConnectorsGoogleChromeGooglechromeconnector;
          [k: string]: unknown;
      }
    | {
          model: "authentik_endpoints_connectors_microsoft_intune.microsoftintuneconnector";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEndpointsConnectorsMicrosoftIntuneMicrosoftintuneconnectorPermissions;
          attrs?: ModelAuthentikEndpointsConnectorsMicrosoftIntuneMicrosoftintuneconnector;
          identifiers: ModelAuthentikEndpointsConnectorsMicrosoftIntuneMicrosoftintuneconnector;
          [k: string]: unknown;
      }
    | {
          model: "authentik_lifecycle.userexpirationrule";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikLifecycleUserexpirationrulePermissions;
          attrs?: ModelAuthentikLifecycleUserexpirationrule;
          identifiers: ModelAuthentikLifecycleUserexpirationrule;
          [k: string]: unknown;
      }
    | {
          model: "authentik_lifecycle.useroffboarding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikLifecycleUseroffboardingPermissions;
          attrs?: ModelAuthentikLifecycleUseroffboarding;
          identifiers: ModelAuthentikLifecycleUseroffboarding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_lifecycle.lifecycleiteration";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikLifecycleLifecycleiterationPermissions;
          attrs?: ModelAuthentikLifecycleLifecycleiteration;
          identifiers: ModelAuthentikLifecycleLifecycleiteration;
          [k: string]: unknown;
      }
    | {
          model: "authentik_lifecycle.lifecyclerule";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikLifecycleLifecyclerulePermissions;
          attrs?: ModelAuthentikLifecycleLifecyclerule;
          identifiers: ModelAuthentikLifecycleLifecyclerule;
          [k: string]: unknown;
      }
    | {
          model: "authentik_lifecycle.review";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikLifecycleReviewPermissions;
          attrs?: ModelAuthentikLifecycleReview;
          identifiers: ModelAuthentikLifecycleReview;
          [k: string]: unknown;
      }
    | {
          model: "authentik_enterprise.license";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEnterpriseLicensePermissions;
          attrs?: ModelAuthentikEnterpriseLicense;
          identifiers: ModelAuthentikEnterpriseLicense;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_unique_password.uniquepasswordpolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesUniquePasswordUniquepasswordpolicyPermissions;
          attrs?: ModelAuthentikPoliciesUniquePasswordUniquepasswordpolicy;
          identifiers: ModelAuthentikPoliciesUniquePasswordUniquepasswordpolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_google_workspace.googleworkspaceprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceproviderPermissions;
          attrs?: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovider;
          identifiers: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_google_workspace.googleworkspaceprovidermapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovidermappingPermissions;
          attrs?: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovidermapping;
          identifiers: ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovidermapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_microsoft_entra.microsoftentraprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraproviderPermissions;
          attrs?: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovider;
          identifiers: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_microsoft_entra.microsoftentraprovidermapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovidermappingPermissions;
          attrs?: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovidermapping;
          identifiers: ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovidermapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_ssf.ssfprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersSsfSsfproviderPermissions;
          attrs?: ModelAuthentikProvidersSsfSsfprovider;
          identifiers: ModelAuthentikProvidersSsfSsfprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_ws_federation.wsfederationprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersWsFederationWsfederationproviderPermissions;
          attrs?: ModelAuthentikProvidersWsFederationWsfederationprovider;
          identifiers: ModelAuthentikProvidersWsFederationWsfederationprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_reports.dataexport";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikReportsDataexportPermissions;
          attrs?: ModelAuthentikReportsDataexport;
          identifiers: ModelAuthentikReportsDataexport;
          [k: string]: unknown;
      }
    | {
          model: "authentik_requests.grantrequest";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRequestsGrantrequestPermissions;
          attrs?: ModelAuthentikRequestsGrantrequest;
          identifiers: ModelAuthentikRequestsGrantrequest;
          [k: string]: unknown;
      }
    | {
          model: "authentik_requests.requestrule";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRequestsRequestrulePermissions;
          attrs?: ModelAuthentikRequestsRequestrule;
          identifiers: ModelAuthentikRequestsRequestrule;
          [k: string]: unknown;
      }
    | {
          model: "authentik_requests.requestrulebinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRequestsRequestrulebindingPermissions;
          attrs?: ModelAuthentikRequestsRequestrulebinding;
          identifiers: ModelAuthentikRequestsRequestrulebinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_requests.requestrulechildbinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRequestsRequestrulechildbindingPermissions;
          attrs?: ModelAuthentikRequestsRequestrulechildbinding;
          identifiers: ModelAuthentikRequestsRequestrulechildbinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_account_lockdown.accountlockdownstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAccountLockdownAccountlockdownstagePermissions;
          attrs?: ModelAuthentikStagesAccountLockdownAccountlockdownstage;
          identifiers: ModelAuthentikStagesAccountLockdownAccountlockdownstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_endpoint_gdtc.authenticatorendpointgdtcstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorEndpointGdtcAuthenticatorendpointgdtcstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorEndpointGdtcAuthenticatorendpointgdtcstage;
          identifiers: ModelAuthentikStagesAuthenticatorEndpointGdtcAuthenticatorendpointgdtcstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_mtls.mutualtlsstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesMtlsMutualtlsstagePermissions;
          attrs?: ModelAuthentikStagesMtlsMutualtlsstage;
          identifiers: ModelAuthentikStagesMtlsMutualtlsstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_source.sourcestage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesSourceSourcestagePermissions;
          attrs?: ModelAuthentikStagesSourceSourcestage;
          identifiers: ModelAuthentikStagesSourceSourcestage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_events.event";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEventsEventPermissions;
          attrs?: ModelAuthentikEventsEvent;
          identifiers: ModelAuthentikEventsEvent;
          [k: string]: unknown;
      }
    | {
          model: "authentik_events.notification";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEventsNotificationPermissions;
          attrs?: ModelAuthentikEventsNotification;
          identifiers: ModelAuthentikEventsNotification;
          [k: string]: unknown;
      }
    | {
          model: "authentik_events.notificationrule";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEventsNotificationrulePermissions;
          attrs?: ModelAuthentikEventsNotificationrule;
          identifiers: ModelAuthentikEventsNotificationrule;
          [k: string]: unknown;
      }
    | {
          model: "authentik_events.notificationtransport";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEventsNotificationtransportPermissions;
          attrs?: ModelAuthentikEventsNotificationtransport;
          identifiers: ModelAuthentikEventsNotificationtransport;
          [k: string]: unknown;
      }
    | {
          model: "authentik_events.notificationwebhookmapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikEventsNotificationwebhookmappingPermissions;
          attrs?: ModelAuthentikEventsNotificationwebhookmapping;
          identifiers: ModelAuthentikEventsNotificationwebhookmapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_flows.flow";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikFlowsFlowPermissions;
          attrs?: ModelAuthentikFlowsFlow;
          identifiers: ModelAuthentikFlowsFlow;
          [k: string]: unknown;
      }
    | {
          model: "authentik_flows.flowstagebinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikFlowsFlowstagebindingPermissions;
          attrs?: ModelAuthentikFlowsFlowstagebinding;
          identifiers: ModelAuthentikFlowsFlowstagebinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_outposts.dockerserviceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikOutpostsDockerserviceconnectionPermissions;
          attrs?: ModelAuthentikOutpostsDockerserviceconnection;
          identifiers: ModelAuthentikOutpostsDockerserviceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_outposts.kubernetesserviceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikOutpostsKubernetesserviceconnectionPermissions;
          attrs?: ModelAuthentikOutpostsKubernetesserviceconnection;
          identifiers: ModelAuthentikOutpostsKubernetesserviceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_outposts.outpost";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikOutpostsOutpostPermissions;
          attrs?: ModelAuthentikOutpostsOutpost;
          identifiers: ModelAuthentikOutpostsOutpost;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_dummy.dummypolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesDummyDummypolicyPermissions;
          attrs?: ModelAuthentikPoliciesDummyDummypolicy;
          identifiers: ModelAuthentikPoliciesDummyDummypolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_event_matcher.eventmatcherpolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesEventMatcherEventmatcherpolicyPermissions;
          attrs?: ModelAuthentikPoliciesEventMatcherEventmatcherpolicy;
          identifiers: ModelAuthentikPoliciesEventMatcherEventmatcherpolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_expiry.passwordexpirypolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesExpiryPasswordexpirypolicyPermissions;
          attrs?: ModelAuthentikPoliciesExpiryPasswordexpirypolicy;
          identifiers: ModelAuthentikPoliciesExpiryPasswordexpirypolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_expression.expressionpolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesExpressionExpressionpolicyPermissions;
          attrs?: ModelAuthentikPoliciesExpressionExpressionpolicy;
          identifiers: ModelAuthentikPoliciesExpressionExpressionpolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_geoip.geoippolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesGeoipGeoippolicyPermissions;
          attrs?: ModelAuthentikPoliciesGeoipGeoippolicy;
          identifiers: ModelAuthentikPoliciesGeoipGeoippolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies.policybinding";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesPolicybindingPermissions;
          attrs?: ModelAuthentikPoliciesPolicybinding;
          identifiers: ModelAuthentikPoliciesPolicybinding;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_password.passwordpolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesPasswordPasswordpolicyPermissions;
          attrs?: ModelAuthentikPoliciesPasswordPasswordpolicy;
          identifiers: ModelAuthentikPoliciesPasswordPasswordpolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_policies_reputation.reputationpolicy";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikPoliciesReputationReputationpolicyPermissions;
          attrs?: ModelAuthentikPoliciesReputationReputationpolicy;
          identifiers: ModelAuthentikPoliciesReputationReputationpolicy;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_ldap.ldapprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersLdapLdapproviderPermissions;
          attrs?: ModelAuthentikProvidersLdapLdapprovider;
          identifiers: ModelAuthentikProvidersLdapLdapprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_oauth2.oauth2dynamicclientregistration";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersOauth2Oauth2DynamicclientregistrationPermissions;
          attrs?: ModelAuthentikProvidersOauth2Oauth2Dynamicclientregistration;
          identifiers: ModelAuthentikProvidersOauth2Oauth2Dynamicclientregistration;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_oauth2.oauth2provider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersOauth2Oauth2ProviderPermissions;
          attrs?: ModelAuthentikProvidersOauth2Oauth2Provider;
          identifiers: ModelAuthentikProvidersOauth2Oauth2Provider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_oauth2.scopemapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersOauth2ScopemappingPermissions;
          attrs?: ModelAuthentikProvidersOauth2Scopemapping;
          identifiers: ModelAuthentikProvidersOauth2Scopemapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_proxy.proxyprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersProxyProxyproviderPermissions;
          attrs?: ModelAuthentikProvidersProxyProxyprovider;
          identifiers: ModelAuthentikProvidersProxyProxyprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_rac.racpropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersRacRacpropertymappingPermissions;
          attrs?: ModelAuthentikProvidersRacRacpropertymapping;
          identifiers: ModelAuthentikProvidersRacRacpropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_rac.racprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersRacRacproviderPermissions;
          attrs?: ModelAuthentikProvidersRacRacprovider;
          identifiers: ModelAuthentikProvidersRacRacprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_radius.radiusprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersRadiusRadiusproviderPermissions;
          attrs?: ModelAuthentikProvidersRadiusRadiusprovider;
          identifiers: ModelAuthentikProvidersRadiusRadiusprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_radius.radiusproviderpropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersRadiusRadiusproviderpropertymappingPermissions;
          attrs?: ModelAuthentikProvidersRadiusRadiusproviderpropertymapping;
          identifiers: ModelAuthentikProvidersRadiusRadiusproviderpropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_saml.samlpropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersSamlSamlpropertymappingPermissions;
          attrs?: ModelAuthentikProvidersSamlSamlpropertymapping;
          identifiers: ModelAuthentikProvidersSamlSamlpropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_saml.samlprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersSamlSamlproviderPermissions;
          attrs?: ModelAuthentikProvidersSamlSamlprovider;
          identifiers: ModelAuthentikProvidersSamlSamlprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_scim.scimmapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersScimScimmappingPermissions;
          attrs?: ModelAuthentikProvidersScimScimmapping;
          identifiers: ModelAuthentikProvidersScimScimmapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_providers_scim.scimprovider";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikProvidersScimScimproviderPermissions;
          attrs?: ModelAuthentikProvidersScimScimprovider;
          identifiers: ModelAuthentikProvidersScimScimprovider;
          [k: string]: unknown;
      }
    | {
          model: "authentik_rbac.custompermission";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRbacCustompermissionPermissions;
          attrs?: ModelAuthentikRbacCustompermission;
          identifiers: ModelAuthentikRbacCustompermission;
          [k: string]: unknown;
      }
    | {
          model: "authentik_rbac.initialpermissions";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRbacInitialpermissionsPermissions;
          attrs?: ModelAuthentikRbacInitialpermissions;
          identifiers: ModelAuthentikRbacInitialpermissions;
          [k: string]: unknown;
      }
    | {
          model: "authentik_rbac.permissioncheck";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRbacPermissioncheckPermissions;
          attrs?: ModelAuthentikRbacPermissioncheck;
          identifiers: ModelAuthentikRbacPermissioncheck;
          [k: string]: unknown;
      }
    | {
          model: "authentik_rbac.role";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikRbacRolePermissions;
          attrs?: ModelAuthentikRbacRole;
          identifiers: ModelAuthentikRbacRole;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_kerberos.groupkerberossourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesKerberosGroupkerberossourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesKerberosGroupkerberossourceconnection;
          identifiers: ModelAuthentikSourcesKerberosGroupkerberossourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_kerberos.kerberossource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesKerberosKerberossourcePermissions;
          attrs?: ModelAuthentikSourcesKerberosKerberossource;
          identifiers: ModelAuthentikSourcesKerberosKerberossource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_kerberos.kerberossourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesKerberosKerberossourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesKerberosKerberossourcepropertymapping;
          identifiers: ModelAuthentikSourcesKerberosKerberossourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_kerberos.userkerberossourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesKerberosUserkerberossourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesKerberosUserkerberossourceconnection;
          identifiers: ModelAuthentikSourcesKerberosUserkerberossourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_ldap.groupldapsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesLdapGroupldapsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesLdapGroupldapsourceconnection;
          identifiers: ModelAuthentikSourcesLdapGroupldapsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_ldap.ldapsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesLdapLdapsourcePermissions;
          attrs?: ModelAuthentikSourcesLdapLdapsource;
          identifiers: ModelAuthentikSourcesLdapLdapsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_ldap.ldapsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesLdapLdapsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesLdapLdapsourcepropertymapping;
          identifiers: ModelAuthentikSourcesLdapLdapsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_ldap.userldapsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesLdapUserldapsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesLdapUserldapsourceconnection;
          identifiers: ModelAuthentikSourcesLdapUserldapsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_oauth.groupoauthsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesOauthGroupoauthsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesOauthGroupoauthsourceconnection;
          identifiers: ModelAuthentikSourcesOauthGroupoauthsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_oauth.oauthsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesOauthOauthsourcePermissions;
          attrs?: ModelAuthentikSourcesOauthOauthsource;
          identifiers: ModelAuthentikSourcesOauthOauthsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_oauth.oauthsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesOauthOauthsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesOauthOauthsourcepropertymapping;
          identifiers: ModelAuthentikSourcesOauthOauthsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_oauth.useroauthsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesOauthUseroauthsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesOauthUseroauthsourceconnection;
          identifiers: ModelAuthentikSourcesOauthUseroauthsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_plex.groupplexsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesPlexGroupplexsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesPlexGroupplexsourceconnection;
          identifiers: ModelAuthentikSourcesPlexGroupplexsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_plex.plexsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesPlexPlexsourcePermissions;
          attrs?: ModelAuthentikSourcesPlexPlexsource;
          identifiers: ModelAuthentikSourcesPlexPlexsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_plex.plexsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesPlexPlexsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesPlexPlexsourcepropertymapping;
          identifiers: ModelAuthentikSourcesPlexPlexsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_plex.userplexsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesPlexUserplexsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesPlexUserplexsourceconnection;
          identifiers: ModelAuthentikSourcesPlexUserplexsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_saml.groupsamlsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesSamlGroupsamlsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesSamlGroupsamlsourceconnection;
          identifiers: ModelAuthentikSourcesSamlGroupsamlsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_saml.samlsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesSamlSamlsourcePermissions;
          attrs?: ModelAuthentikSourcesSamlSamlsource;
          identifiers: ModelAuthentikSourcesSamlSamlsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_saml.samlsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesSamlSamlsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesSamlSamlsourcepropertymapping;
          identifiers: ModelAuthentikSourcesSamlSamlsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_saml.usersamlsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesSamlUsersamlsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesSamlUsersamlsourceconnection;
          identifiers: ModelAuthentikSourcesSamlUsersamlsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_scim.scimsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesScimScimsourcePermissions;
          attrs?: ModelAuthentikSourcesScimScimsource;
          identifiers: ModelAuthentikSourcesScimScimsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_scim.scimsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesScimScimsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesScimScimsourcepropertymapping;
          identifiers: ModelAuthentikSourcesScimScimsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_telegram.grouptelegramsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesTelegramGrouptelegramsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesTelegramGrouptelegramsourceconnection;
          identifiers: ModelAuthentikSourcesTelegramGrouptelegramsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_telegram.telegramsource";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesTelegramTelegramsourcePermissions;
          attrs?: ModelAuthentikSourcesTelegramTelegramsource;
          identifiers: ModelAuthentikSourcesTelegramTelegramsource;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_telegram.telegramsourcepropertymapping";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesTelegramTelegramsourcepropertymappingPermissions;
          attrs?: ModelAuthentikSourcesTelegramTelegramsourcepropertymapping;
          identifiers: ModelAuthentikSourcesTelegramTelegramsourcepropertymapping;
          [k: string]: unknown;
      }
    | {
          model: "authentik_sources_telegram.usertelegramsourceconnection";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikSourcesTelegramUsertelegramsourceconnectionPermissions;
          attrs?: ModelAuthentikSourcesTelegramUsertelegramsourceconnection;
          identifiers: ModelAuthentikSourcesTelegramUsertelegramsourceconnection;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_duo.authenticatorduostage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorDuoAuthenticatorduostagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorDuoAuthenticatorduostage;
          identifiers: ModelAuthentikStagesAuthenticatorDuoAuthenticatorduostage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_duo.duodevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorDuoDuodevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorDuoDuodevice;
          identifiers: ModelAuthentikStagesAuthenticatorDuoDuodevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_email.authenticatoremailstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorEmailAuthenticatoremailstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorEmailAuthenticatoremailstage;
          identifiers: ModelAuthentikStagesAuthenticatorEmailAuthenticatoremailstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_email.emaildevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorEmailEmaildevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorEmailEmaildevice;
          identifiers: ModelAuthentikStagesAuthenticatorEmailEmaildevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_sms.authenticatorsmsstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorSmsAuthenticatorsmsstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorSmsAuthenticatorsmsstage;
          identifiers: ModelAuthentikStagesAuthenticatorSmsAuthenticatorsmsstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_sms.smsdevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorSmsSmsdevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorSmsSmsdevice;
          identifiers: ModelAuthentikStagesAuthenticatorSmsSmsdevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_static.authenticatorstaticstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorStaticAuthenticatorstaticstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorStaticAuthenticatorstaticstage;
          identifiers: ModelAuthentikStagesAuthenticatorStaticAuthenticatorstaticstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_static.staticdevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorStaticStaticdevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorStaticStaticdevice;
          identifiers: ModelAuthentikStagesAuthenticatorStaticStaticdevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_totp.authenticatortotpstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorTotpAuthenticatortotpstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorTotpAuthenticatortotpstage;
          identifiers: ModelAuthentikStagesAuthenticatorTotpAuthenticatortotpstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_totp.totpdevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorTotpTotpdevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorTotpTotpdevice;
          identifiers: ModelAuthentikStagesAuthenticatorTotpTotpdevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_validate.authenticatorvalidatestage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorValidateAuthenticatorvalidatestagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorValidateAuthenticatorvalidatestage;
          identifiers: ModelAuthentikStagesAuthenticatorValidateAuthenticatorvalidatestage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_webauthn.authenticatorwebauthnstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorWebauthnAuthenticatorwebauthnstagePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorWebauthnAuthenticatorwebauthnstage;
          identifiers: ModelAuthentikStagesAuthenticatorWebauthnAuthenticatorwebauthnstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_authenticator_webauthn.webauthndevice";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesAuthenticatorWebauthnWebauthndevicePermissions;
          attrs?: ModelAuthentikStagesAuthenticatorWebauthnWebauthndevice;
          identifiers: ModelAuthentikStagesAuthenticatorWebauthnWebauthndevice;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_captcha.captchastage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesCaptchaCaptchastagePermissions;
          attrs?: ModelAuthentikStagesCaptchaCaptchastage;
          identifiers: ModelAuthentikStagesCaptchaCaptchastage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_consent.consentstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesConsentConsentstagePermissions;
          attrs?: ModelAuthentikStagesConsentConsentstage;
          identifiers: ModelAuthentikStagesConsentConsentstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_deny.denystage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesDenyDenystagePermissions;
          attrs?: ModelAuthentikStagesDenyDenystage;
          identifiers: ModelAuthentikStagesDenyDenystage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_dummy.dummystage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesDummyDummystagePermissions;
          attrs?: ModelAuthentikStagesDummyDummystage;
          identifiers: ModelAuthentikStagesDummyDummystage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_email.emailstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesEmailEmailstagePermissions;
          attrs?: ModelAuthentikStagesEmailEmailstage;
          identifiers: ModelAuthentikStagesEmailEmailstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_identification.identificationstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesIdentificationIdentificationstagePermissions;
          attrs?: ModelAuthentikStagesIdentificationIdentificationstage;
          identifiers: ModelAuthentikStagesIdentificationIdentificationstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_invitation.invitation";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesInvitationInvitationPermissions;
          attrs?: ModelAuthentikStagesInvitationInvitation;
          identifiers: ModelAuthentikStagesInvitationInvitation;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_invitation.invitationstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesInvitationInvitationstagePermissions;
          attrs?: ModelAuthentikStagesInvitationInvitationstage;
          identifiers: ModelAuthentikStagesInvitationInvitationstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_password.passwordstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesPasswordPasswordstagePermissions;
          attrs?: ModelAuthentikStagesPasswordPasswordstage;
          identifiers: ModelAuthentikStagesPasswordPasswordstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_prompt.prompt";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesPromptPromptPermissions;
          attrs?: ModelAuthentikStagesPromptPrompt;
          identifiers: ModelAuthentikStagesPromptPrompt;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_prompt.promptstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesPromptPromptstagePermissions;
          attrs?: ModelAuthentikStagesPromptPromptstage;
          identifiers: ModelAuthentikStagesPromptPromptstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_redirect.redirectstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesRedirectRedirectstagePermissions;
          attrs?: ModelAuthentikStagesRedirectRedirectstage;
          identifiers: ModelAuthentikStagesRedirectRedirectstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_user_delete.userdeletestage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesUserDeleteUserdeletestagePermissions;
          attrs?: ModelAuthentikStagesUserDeleteUserdeletestage;
          identifiers: ModelAuthentikStagesUserDeleteUserdeletestage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_user_login.userloginstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesUserLoginUserloginstagePermissions;
          attrs?: ModelAuthentikStagesUserLoginUserloginstage;
          identifiers: ModelAuthentikStagesUserLoginUserloginstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_user_logout.userlogoutstage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesUserLogoutUserlogoutstagePermissions;
          attrs?: ModelAuthentikStagesUserLogoutUserlogoutstage;
          identifiers: ModelAuthentikStagesUserLogoutUserlogoutstage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_stages_user_write.userwritestage";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikStagesUserWriteUserwritestagePermissions;
          attrs?: ModelAuthentikStagesUserWriteUserwritestage;
          identifiers: ModelAuthentikStagesUserWriteUserwritestage;
          [k: string]: unknown;
      }
    | {
          model: "authentik_tasks_schedules.schedule";
          id?: string;
          state?: "absent" | "created" | "must_created" | "present";
          conditions?: boolean[];
          permissions?: ModelAuthentikTasksSchedulesSchedulePermissions;
          attrs?: ModelAuthentikTasksSchedulesSchedule;
          identifiers: ModelAuthentikTasksSchedulesSchedule;
          [k: string]: unknown;
      };
export type ModelAuthentikBlueprintsBlueprintinstancePermissions = {
    permission:
        | "add_blueprintinstance"
        | "change_blueprintinstance"
        | "delete_blueprintinstance"
        | "view_blueprintinstance";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikBlueprintsMetaapplyblueprintPermissions = {
    permission:
        | "add_metaapplyblueprint"
        | "change_metaapplyblueprint"
        | "delete_metaapplyblueprint"
        | "view_metaapplyblueprint";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikBrandsBrandPermissions = {
    permission: "add_brand" | "change_brand" | "delete_brand" | "view_brand";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreActorPermissions = {
    permission: "add_actor" | "change_actor" | "delete_actor" | "view_actor";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreApplicationPermissions = {
    permission:
        | "add_application"
        | "change_application"
        | "delete_application"
        | "view_application";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreApplicationentitlementPermissions = {
    permission:
        | "add_applicationentitlement"
        | "change_applicationentitlement"
        | "delete_applicationentitlement"
        | "view_applicationentitlement";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreGroupPermissions = {
    permission:
        | "add_group"
        | "add_user_to_group"
        | "change_group"
        | "delete_group"
        | "disable_group_superuser"
        | "enable_group_superuser"
        | "remove_user_from_group"
        | "view_group";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreObjectattributePermissions = {
    permission:
        | "add_objectattribute"
        | "change_objectattribute"
        | "delete_objectattribute"
        | "view_objectattribute";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreTokenPermissions = {
    permission:
        | "add_token"
        | "change_token"
        | "delete_token"
        | "set_token_key"
        | "view_token"
        | "view_token_key";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCoreUserPermissions = {
    permission:
        | "add_user"
        | "change_user"
        | "delete_user"
        | "impersonate"
        | "preview_user"
        | "reset_user_password"
        | "view_user"
        | "view_user_applications";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikCryptoCertificatekeypairPermissions = {
    permission:
        | "add_certificatekeypair"
        | "change_certificatekeypair"
        | "delete_certificatekeypair"
        | "view_certificatekeypair"
        | "view_certificatekeypair_certificate"
        | "view_certificatekeypair_key";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsAgentAgentconnectorPermissions = {
    permission:
        | "add_agentconnector"
        | "change_agentconnector"
        | "delete_agentconnector"
        | "view_agentconnector";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsAgentAgentdeviceuserbindingPermissions = {
    permission:
        | "add_agentdeviceuserbinding"
        | "change_agentdeviceuserbinding"
        | "delete_agentdeviceuserbinding"
        | "view_agentdeviceuserbinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsAgentEnrollmenttokenPermissions = {
    permission:
        | "add_enrollmenttoken"
        | "change_enrollmenttoken"
        | "delete_enrollmenttoken"
        | "view_enrollment_token_key"
        | "view_enrollmenttoken";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsDeviceaccessgroupPermissions = {
    permission:
        | "add_deviceaccessgroup"
        | "change_deviceaccessgroup"
        | "delete_deviceaccessgroup"
        | "view_deviceaccessgroup";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsDeviceuserbindingPermissions = {
    permission:
        | "add_deviceuserbinding"
        | "change_deviceuserbinding"
        | "delete_deviceuserbinding"
        | "view_deviceuserbinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsEndpointstagePermissions = {
    permission:
        | "add_endpointstage"
        | "change_endpointstage"
        | "delete_endpointstage"
        | "view_endpointstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikAgentsAgentPermissions = {
    permission:
        | "add_agent"
        | "add_agent_self_service"
        | "change_agent"
        | "delete_agent"
        | "view_agent";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsFleetFleetconnectorPermissions = {
    permission:
        | "add_fleetconnector"
        | "change_fleetconnector"
        | "delete_fleetconnector"
        | "view_fleetconnector";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsGoogleChromeGooglechromeconnectorPermissions = {
    permission:
        | "add_googlechromeconnector"
        | "change_googlechromeconnector"
        | "delete_googlechromeconnector"
        | "view_googlechromeconnector";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEndpointsConnectorsMicrosoftIntuneMicrosoftintuneconnectorPermissions = {
    permission:
        | "add_microsoftintuneconnector"
        | "change_microsoftintuneconnector"
        | "delete_microsoftintuneconnector"
        | "view_microsoftintuneconnector";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikLifecycleUserexpirationrulePermissions = {
    permission:
        | "add_userexpirationrule"
        | "change_userexpirationrule"
        | "delete_userexpirationrule"
        | "view_userexpirationrule";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikLifecycleUseroffboardingPermissions = {
    permission:
        | "add_useroffboarding"
        | "change_useroffboarding"
        | "delete_useroffboarding"
        | "view_useroffboarding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikLifecycleLifecycleiterationPermissions = {
    permission:
        | "add_lifecycleiteration"
        | "change_lifecycleiteration"
        | "delete_lifecycleiteration"
        | "view_lifecycleiteration";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikLifecycleLifecyclerulePermissions = {
    permission:
        | "add_lifecyclerule"
        | "change_lifecyclerule"
        | "delete_lifecyclerule"
        | "view_lifecyclerule";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikLifecycleReviewPermissions = {
    permission: "add_review" | "change_review" | "delete_review" | "view_review";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEnterpriseLicensePermissions = {
    permission: "add_license" | "change_license" | "delete_license" | "view_license";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesUniquePasswordUniquepasswordpolicyPermissions = {
    permission:
        | "add_uniquepasswordpolicy"
        | "change_uniquepasswordpolicy"
        | "delete_uniquepasswordpolicy"
        | "view_uniquepasswordpolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceproviderPermissions = {
    permission:
        | "add_googleworkspaceprovider"
        | "change_googleworkspaceprovider"
        | "delete_googleworkspaceprovider"
        | "view_googleworkspaceprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovidermappingPermissions = {
    permission:
        | "add_googleworkspaceprovidermapping"
        | "change_googleworkspaceprovidermapping"
        | "delete_googleworkspaceprovidermapping"
        | "view_googleworkspaceprovidermapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersMicrosoftEntraMicrosoftentraproviderPermissions = {
    permission:
        | "add_microsoftentraprovider"
        | "change_microsoftentraprovider"
        | "delete_microsoftentraprovider"
        | "view_microsoftentraprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovidermappingPermissions = {
    permission:
        | "add_microsoftentraprovidermapping"
        | "change_microsoftentraprovidermapping"
        | "delete_microsoftentraprovidermapping"
        | "view_microsoftentraprovidermapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersSsfSsfproviderPermissions = {
    permission:
        | "add_ssfprovider"
        | "add_stream"
        | "change_ssfprovider"
        | "delete_ssfprovider"
        | "view_ssfprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersWsFederationWsfederationproviderPermissions = {
    permission:
        | "add_wsfederationprovider"
        | "change_wsfederationprovider"
        | "delete_wsfederationprovider"
        | "view_wsfederationprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikReportsDataexportPermissions = {
    permission: "add_dataexport" | "change_dataexport" | "delete_dataexport" | "view_dataexport";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRequestsGrantrequestPermissions = {
    permission:
        | "add_grantrequest"
        | "change_grantrequest"
        | "delete_grantrequest"
        | "fulfill_grantrequest"
        | "request_grantrequest"
        | "revoke_grantrequest"
        | "view_grantrequest";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRequestsRequestrulePermissions = {
    permission:
        | "add_requestrule"
        | "change_requestrule"
        | "delete_requestrule"
        | "view_requestrule";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRequestsRequestrulebindingPermissions = {
    permission:
        | "add_requestrulebinding"
        | "change_requestrulebinding"
        | "delete_requestrulebinding"
        | "view_requestrulebinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRequestsRequestrulechildbindingPermissions = {
    permission:
        | "add_requestrulechildbinding"
        | "change_requestrulechildbinding"
        | "delete_requestrulechildbinding"
        | "view_requestrulechildbinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAccountLockdownAccountlockdownstagePermissions = {
    permission:
        | "add_accountlockdownstage"
        | "change_accountlockdownstage"
        | "delete_accountlockdownstage"
        | "view_accountlockdownstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorEndpointGdtcAuthenticatorendpointgdtcstagePermissions =
    {
        permission:
            | "add_authenticatorendpointgdtcstage"
            | "change_authenticatorendpointgdtcstage"
            | "delete_authenticatorendpointgdtcstage"
            | "view_authenticatorendpointgdtcstage";
        user?: number;
        role?: string;
        [k: string]: unknown;
    }[];
export type ModelAuthentikStagesMtlsMutualtlsstagePermissions = {
    permission:
        | "add_mutualtlsstage"
        | "change_mutualtlsstage"
        | "delete_mutualtlsstage"
        | "pass_outpost_certificate"
        | "view_mutualtlsstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesSourceSourcestagePermissions = {
    permission:
        | "add_sourcestage"
        | "change_sourcestage"
        | "delete_sourcestage"
        | "view_sourcestage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEventsEventPermissions = {
    permission: "add_event" | "change_event" | "delete_event" | "view_event";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEventsNotificationPermissions = {
    permission:
        | "add_notification"
        | "change_notification"
        | "delete_notification"
        | "view_notification";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEventsNotificationrulePermissions = {
    permission:
        | "add_notificationrule"
        | "change_notificationrule"
        | "delete_notificationrule"
        | "view_notificationrule";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEventsNotificationtransportPermissions = {
    permission:
        | "add_notificationtransport"
        | "change_notificationtransport"
        | "delete_notificationtransport"
        | "view_notificationtransport";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikEventsNotificationwebhookmappingPermissions = {
    permission:
        | "add_notificationwebhookmapping"
        | "change_notificationwebhookmapping"
        | "delete_notificationwebhookmapping"
        | "view_notificationwebhookmapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikFlowsFlowPermissions = {
    permission:
        | "add_flow"
        | "change_flow"
        | "clear_flow_cache"
        | "delete_flow"
        | "export_flow"
        | "inspect_flow"
        | "view_flow"
        | "view_flow_cache";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikFlowsFlowstagebindingPermissions = {
    permission:
        | "add_flowstagebinding"
        | "change_flowstagebinding"
        | "delete_flowstagebinding"
        | "view_flowstagebinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikOutpostsDockerserviceconnectionPermissions = {
    permission:
        | "add_dockerserviceconnection"
        | "change_dockerserviceconnection"
        | "delete_dockerserviceconnection"
        | "view_dockerserviceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikOutpostsKubernetesserviceconnectionPermissions = {
    permission:
        | "add_kubernetesserviceconnection"
        | "change_kubernetesserviceconnection"
        | "delete_kubernetesserviceconnection"
        | "view_kubernetesserviceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikOutpostsOutpostPermissions = {
    permission: "add_outpost" | "change_outpost" | "delete_outpost" | "view_outpost";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesDummyDummypolicyPermissions = {
    permission:
        | "add_dummypolicy"
        | "change_dummypolicy"
        | "delete_dummypolicy"
        | "view_dummypolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesEventMatcherEventmatcherpolicyPermissions = {
    permission:
        | "add_eventmatcherpolicy"
        | "change_eventmatcherpolicy"
        | "delete_eventmatcherpolicy"
        | "view_eventmatcherpolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesExpiryPasswordexpirypolicyPermissions = {
    permission:
        | "add_passwordexpirypolicy"
        | "change_passwordexpirypolicy"
        | "delete_passwordexpirypolicy"
        | "view_passwordexpirypolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesExpressionExpressionpolicyPermissions = {
    permission:
        | "add_expressionpolicy"
        | "change_expressionpolicy"
        | "delete_expressionpolicy"
        | "view_expressionpolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesGeoipGeoippolicyPermissions = {
    permission:
        | "add_geoippolicy"
        | "change_geoippolicy"
        | "delete_geoippolicy"
        | "view_geoippolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesPolicybindingPermissions = {
    permission:
        | "add_policybinding"
        | "change_policybinding"
        | "delete_policybinding"
        | "view_policybinding";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesPasswordPasswordpolicyPermissions = {
    permission:
        | "add_passwordpolicy"
        | "change_passwordpolicy"
        | "delete_passwordpolicy"
        | "view_passwordpolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikPoliciesReputationReputationpolicyPermissions = {
    permission:
        | "add_reputationpolicy"
        | "change_reputationpolicy"
        | "delete_reputationpolicy"
        | "view_reputationpolicy";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersLdapLdapproviderPermissions = {
    permission:
        | "add_ldapprovider"
        | "change_ldapprovider"
        | "delete_ldapprovider"
        | "search_full_directory"
        | "view_ldapprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersOauth2Oauth2DynamicclientregistrationPermissions = {
    permission:
        | "add_oauth2dynamicclientregistration"
        | "change_oauth2dynamicclientregistration"
        | "delete_oauth2dynamicclientregistration"
        | "view_oauth2dynamicclientregistration";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersOauth2Oauth2ProviderPermissions = {
    permission:
        | "add_oauth2provider"
        | "change_oauth2provider"
        | "delete_oauth2provider"
        | "view_oauth2provider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersOauth2ScopemappingPermissions = {
    permission:
        | "add_scopemapping"
        | "change_scopemapping"
        | "delete_scopemapping"
        | "view_scopemapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersProxyProxyproviderPermissions = {
    permission:
        | "add_proxyprovider"
        | "change_proxyprovider"
        | "delete_proxyprovider"
        | "view_proxyprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersRacRacpropertymappingPermissions = {
    permission:
        | "add_racpropertymapping"
        | "change_racpropertymapping"
        | "delete_racpropertymapping"
        | "view_racpropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersRacRacproviderPermissions = {
    permission:
        | "add_racprovider"
        | "change_racprovider"
        | "delete_racprovider"
        | "view_racprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersRadiusRadiusproviderPermissions = {
    permission:
        | "add_radiusprovider"
        | "change_radiusprovider"
        | "delete_radiusprovider"
        | "view_radiusprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersRadiusRadiusproviderpropertymappingPermissions = {
    permission:
        | "add_radiusproviderpropertymapping"
        | "change_radiusproviderpropertymapping"
        | "delete_radiusproviderpropertymapping"
        | "view_radiusproviderpropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersSamlSamlpropertymappingPermissions = {
    permission:
        | "add_samlpropertymapping"
        | "change_samlpropertymapping"
        | "delete_samlpropertymapping"
        | "view_samlpropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersSamlSamlproviderPermissions = {
    permission:
        | "add_samlprovider"
        | "change_samlprovider"
        | "delete_samlprovider"
        | "view_samlprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersScimScimmappingPermissions = {
    permission:
        | "add_scimmapping"
        | "change_scimmapping"
        | "delete_scimmapping"
        | "view_scimmapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikProvidersScimScimproviderPermissions = {
    permission:
        | "add_scimprovider"
        | "change_scimprovider"
        | "delete_scimprovider"
        | "view_scimprovider";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRbacCustompermissionPermissions = {
    permission:
        | "add_custompermission"
        | "change_custompermission"
        | "delete_custompermission"
        | "view_custompermission";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRbacInitialpermissionsPermissions = {
    permission:
        | "add_initialpermissions"
        | "change_initialpermissions"
        | "delete_initialpermissions"
        | "view_initialpermissions";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRbacPermissioncheckPermissions = {
    permission:
        | "add_permissioncheck"
        | "change_permissioncheck"
        | "delete_permissioncheck"
        | "view_permissioncheck";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikRbacRolePermissions = {
    permission:
        | "add_role"
        | "assign_role_permissions"
        | "change_role"
        | "delete_role"
        | "unassign_role_permissions"
        | "view_role";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesKerberosGroupkerberossourceconnectionPermissions = {
    permission:
        | "add_groupkerberossourceconnection"
        | "change_groupkerberossourceconnection"
        | "delete_groupkerberossourceconnection"
        | "view_groupkerberossourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesKerberosKerberossourcePermissions = {
    permission:
        | "add_kerberossource"
        | "change_kerberossource"
        | "delete_kerberossource"
        | "view_kerberossource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesKerberosKerberossourcepropertymappingPermissions = {
    permission:
        | "add_kerberossourcepropertymapping"
        | "change_kerberossourcepropertymapping"
        | "delete_kerberossourcepropertymapping"
        | "view_kerberossourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesKerberosUserkerberossourceconnectionPermissions = {
    permission:
        | "add_userkerberossourceconnection"
        | "change_userkerberossourceconnection"
        | "delete_userkerberossourceconnection"
        | "view_userkerberossourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesLdapGroupldapsourceconnectionPermissions = {
    permission:
        | "add_groupldapsourceconnection"
        | "change_groupldapsourceconnection"
        | "delete_groupldapsourceconnection"
        | "view_groupldapsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesLdapLdapsourcePermissions = {
    permission: "add_ldapsource" | "change_ldapsource" | "delete_ldapsource" | "view_ldapsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesLdapLdapsourcepropertymappingPermissions = {
    permission:
        | "add_ldapsourcepropertymapping"
        | "change_ldapsourcepropertymapping"
        | "delete_ldapsourcepropertymapping"
        | "view_ldapsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesLdapUserldapsourceconnectionPermissions = {
    permission:
        | "add_userldapsourceconnection"
        | "change_userldapsourceconnection"
        | "delete_userldapsourceconnection"
        | "view_userldapsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesOauthGroupoauthsourceconnectionPermissions = {
    permission:
        | "add_groupoauthsourceconnection"
        | "change_groupoauthsourceconnection"
        | "delete_groupoauthsourceconnection"
        | "view_groupoauthsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesOauthOauthsourcePermissions = {
    permission:
        | "add_oauthsource"
        | "change_oauthsource"
        | "delete_oauthsource"
        | "view_oauthsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesOauthOauthsourcepropertymappingPermissions = {
    permission:
        | "add_oauthsourcepropertymapping"
        | "change_oauthsourcepropertymapping"
        | "delete_oauthsourcepropertymapping"
        | "view_oauthsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesOauthUseroauthsourceconnectionPermissions = {
    permission:
        | "add_useroauthsourceconnection"
        | "change_useroauthsourceconnection"
        | "delete_useroauthsourceconnection"
        | "view_useroauthsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesPlexGroupplexsourceconnectionPermissions = {
    permission:
        | "add_groupplexsourceconnection"
        | "change_groupplexsourceconnection"
        | "delete_groupplexsourceconnection"
        | "view_groupplexsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesPlexPlexsourcePermissions = {
    permission: "add_plexsource" | "change_plexsource" | "delete_plexsource" | "view_plexsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesPlexPlexsourcepropertymappingPermissions = {
    permission:
        | "add_plexsourcepropertymapping"
        | "change_plexsourcepropertymapping"
        | "delete_plexsourcepropertymapping"
        | "view_plexsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesPlexUserplexsourceconnectionPermissions = {
    permission:
        | "add_userplexsourceconnection"
        | "change_userplexsourceconnection"
        | "delete_userplexsourceconnection"
        | "view_userplexsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesSamlGroupsamlsourceconnectionPermissions = {
    permission:
        | "add_groupsamlsourceconnection"
        | "change_groupsamlsourceconnection"
        | "delete_groupsamlsourceconnection"
        | "view_groupsamlsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesSamlSamlsourcePermissions = {
    permission: "add_samlsource" | "change_samlsource" | "delete_samlsource" | "view_samlsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesSamlSamlsourcepropertymappingPermissions = {
    permission:
        | "add_samlsourcepropertymapping"
        | "change_samlsourcepropertymapping"
        | "delete_samlsourcepropertymapping"
        | "view_samlsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesSamlUsersamlsourceconnectionPermissions = {
    permission:
        | "add_usersamlsourceconnection"
        | "change_usersamlsourceconnection"
        | "delete_usersamlsourceconnection"
        | "view_usersamlsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesScimScimsourcePermissions = {
    permission: "add_scimsource" | "change_scimsource" | "delete_scimsource" | "view_scimsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesScimScimsourcepropertymappingPermissions = {
    permission:
        | "add_scimsourcepropertymapping"
        | "change_scimsourcepropertymapping"
        | "delete_scimsourcepropertymapping"
        | "view_scimsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesTelegramGrouptelegramsourceconnectionPermissions = {
    permission:
        | "add_grouptelegramsourceconnection"
        | "change_grouptelegramsourceconnection"
        | "delete_grouptelegramsourceconnection"
        | "view_grouptelegramsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesTelegramTelegramsourcePermissions = {
    permission:
        | "add_telegramsource"
        | "change_telegramsource"
        | "delete_telegramsource"
        | "view_telegramsource";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesTelegramTelegramsourcepropertymappingPermissions = {
    permission:
        | "add_telegramsourcepropertymapping"
        | "change_telegramsourcepropertymapping"
        | "delete_telegramsourcepropertymapping"
        | "view_telegramsourcepropertymapping";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikSourcesTelegramUsertelegramsourceconnectionPermissions = {
    permission:
        | "add_usertelegramsourceconnection"
        | "change_usertelegramsourceconnection"
        | "delete_usertelegramsourceconnection"
        | "view_usertelegramsourceconnection";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorDuoAuthenticatorduostagePermissions = {
    permission:
        | "add_authenticatorduostage"
        | "change_authenticatorduostage"
        | "delete_authenticatorduostage"
        | "view_authenticatorduostage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorDuoDuodevicePermissions = {
    permission: "add_duodevice" | "change_duodevice" | "delete_duodevice" | "view_duodevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorEmailAuthenticatoremailstagePermissions = {
    permission:
        | "add_authenticatoremailstage"
        | "change_authenticatoremailstage"
        | "delete_authenticatoremailstage"
        | "view_authenticatoremailstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorEmailEmaildevicePermissions = {
    permission:
        | "add_emaildevice"
        | "change_emaildevice"
        | "delete_emaildevice"
        | "view_emaildevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorSmsAuthenticatorsmsstagePermissions = {
    permission:
        | "add_authenticatorsmsstage"
        | "change_authenticatorsmsstage"
        | "delete_authenticatorsmsstage"
        | "view_authenticatorsmsstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorSmsSmsdevicePermissions = {
    permission: "add_smsdevice" | "change_smsdevice" | "delete_smsdevice" | "view_smsdevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorStaticAuthenticatorstaticstagePermissions = {
    permission:
        | "add_authenticatorstaticstage"
        | "change_authenticatorstaticstage"
        | "delete_authenticatorstaticstage"
        | "view_authenticatorstaticstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorStaticStaticdevicePermissions = {
    permission:
        | "add_staticdevice"
        | "change_staticdevice"
        | "delete_staticdevice"
        | "view_staticdevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorTotpAuthenticatortotpstagePermissions = {
    permission:
        | "add_authenticatortotpstage"
        | "change_authenticatortotpstage"
        | "delete_authenticatortotpstage"
        | "view_authenticatortotpstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorTotpTotpdevicePermissions = {
    permission: "add_totpdevice" | "change_totpdevice" | "delete_totpdevice" | "view_totpdevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorValidateAuthenticatorvalidatestagePermissions = {
    permission:
        | "add_authenticatorvalidatestage"
        | "change_authenticatorvalidatestage"
        | "delete_authenticatorvalidatestage"
        | "view_authenticatorvalidatestage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorWebauthnAuthenticatorwebauthnstagePermissions = {
    permission:
        | "add_authenticatorwebauthnstage"
        | "change_authenticatorwebauthnstage"
        | "delete_authenticatorwebauthnstage"
        | "view_authenticatorwebauthnstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesAuthenticatorWebauthnWebauthndevicePermissions = {
    permission:
        | "add_webauthndevice"
        | "change_webauthndevice"
        | "delete_webauthndevice"
        | "view_webauthndevice";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesCaptchaCaptchastagePermissions = {
    permission:
        | "add_captchastage"
        | "change_captchastage"
        | "delete_captchastage"
        | "view_captchastage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesConsentConsentstagePermissions = {
    permission:
        | "add_consentstage"
        | "change_consentstage"
        | "delete_consentstage"
        | "view_consentstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesDenyDenystagePermissions = {
    permission: "add_denystage" | "change_denystage" | "delete_denystage" | "view_denystage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesDummyDummystagePermissions = {
    permission: "add_dummystage" | "change_dummystage" | "delete_dummystage" | "view_dummystage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesEmailEmailstagePermissions = {
    permission: "add_emailstage" | "change_emailstage" | "delete_emailstage" | "view_emailstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesIdentificationIdentificationstagePermissions = {
    permission:
        | "add_identificationstage"
        | "change_identificationstage"
        | "delete_identificationstage"
        | "view_identificationstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesInvitationInvitationPermissions = {
    permission: "add_invitation" | "change_invitation" | "delete_invitation" | "view_invitation";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesInvitationInvitationstagePermissions = {
    permission:
        | "add_invitationstage"
        | "change_invitationstage"
        | "delete_invitationstage"
        | "view_invitationstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesPasswordPasswordstagePermissions = {
    permission:
        | "add_passwordstage"
        | "change_passwordstage"
        | "delete_passwordstage"
        | "view_passwordstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesPromptPromptPermissions = {
    permission: "add_prompt" | "change_prompt" | "delete_prompt" | "view_prompt";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesPromptPromptstagePermissions = {
    permission:
        | "add_promptstage"
        | "change_promptstage"
        | "delete_promptstage"
        | "view_promptstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesRedirectRedirectstagePermissions = {
    permission:
        | "add_redirectstage"
        | "change_redirectstage"
        | "delete_redirectstage"
        | "view_redirectstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesUserDeleteUserdeletestagePermissions = {
    permission:
        | "add_userdeletestage"
        | "change_userdeletestage"
        | "delete_userdeletestage"
        | "view_userdeletestage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesUserLoginUserloginstagePermissions = {
    permission:
        | "add_userloginstage"
        | "change_userloginstage"
        | "delete_userloginstage"
        | "view_userloginstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesUserLogoutUserlogoutstagePermissions = {
    permission:
        | "add_userlogoutstage"
        | "change_userlogoutstage"
        | "delete_userlogoutstage"
        | "view_userlogoutstage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikStagesUserWriteUserwritestagePermissions = {
    permission:
        | "add_userwritestage"
        | "change_userwritestage"
        | "delete_userwritestage"
        | "view_userwritestage";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];
export type ModelAuthentikTasksSchedulesSchedulePermissions = {
    permission: "change_schedule" | "send_schedule" | "view_schedule";
    user?: number;
    role?: string;
    [k: string]: unknown;
}[];

export interface Blueprint {
    version: number;
    metadata?: {
        name: string;
        labels?: {
            [k: string]: string;
        };
        [k: string]: unknown;
    };
    context?: {
        [k: string]: unknown;
    };
    entries:
        | BlueprintEntry[]
        | {
              [k: string]: BlueprintEntry[];
          };
    [k: string]: unknown;
}
export interface ModelAuthentikBlueprintsBlueprintinstance {
    name?: string | KeyKeyof;
    path?: string | KeyKeyof;
    context?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    content?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface KeyKeyof {
    $type: "keyof";
    ref: string;
    [k: string]: unknown;
}
export interface ModelAuthentikBlueprintsMetaapplyblueprint {
    identifiers?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    required?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikBrandsBrand {
    domain?: string | KeyKeyof;
    default?: boolean | KeyKeyof;
    branding_title?: string | KeyKeyof;
    branding_logo?: string | KeyKeyof;
    branding_favicon?: string | KeyKeyof;
    branding_custom_css?: string | KeyKeyof;
    branding_default_flow_background?: string | KeyKeyof;
    branding_map_tiles?: string | KeyKeyof;
    flow_authentication?: (string | null) | KeyKeyof;
    flow_user_switch?: (string | null) | KeyKeyof;
    flow_invalidation?: (string | null) | KeyKeyof;
    flow_recovery?: (string | null) | KeyKeyof;
    flow_unenrollment?: (string | null) | KeyKeyof;
    flow_user_settings?: (string | null) | KeyKeyof;
    flow_device_code?: (string | null) | KeyKeyof;
    flow_lockdown?: (string | null) | KeyKeyof;
    flow_request?: (string | null) | KeyKeyof;
    default_application?: (string | null) | KeyKeyof;
    web_certificate?: (string | null) | KeyKeyof;
    client_certificates?: (string | KeyKeyof)[] | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreActor {
    username?: string | KeyKeyof;
    name?: string | KeyKeyof;
    is_active?: boolean | KeyKeyof;
    last_login?: (string | null) | KeyKeyof;
    groups?: (string | KeyKeyof)[] | KeyKeyof;
    roles?: (string | KeyKeyof)[] | KeyKeyof;
    email?: string | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    path?: string | KeyKeyof;
    type?: ("internal" | "external" | "service_account" | "internal_service_account") | KeyKeyof;
    password?: (string | null) | KeyKeyof;
    password_hash?: (string | null) | KeyKeyof;
    permissions?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreApplication {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    provider?: (number | null) | KeyKeyof;
    backchannel_providers?: (number | KeyKeyof)[] | KeyKeyof;
    open_in_new_tab?: boolean | KeyKeyof;
    meta_launch_url?: string | KeyKeyof;
    meta_icon?: string | KeyKeyof;
    meta_description?: string | KeyKeyof;
    meta_publisher?: string | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    group?: string | KeyKeyof;
    meta_hide?: boolean | KeyKeyof;
    icon?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreApplicationentitlement {
    name?: string | KeyKeyof;
    app?: string | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreGroup {
    name?: string | KeyKeyof;
    is_superuser?: boolean | KeyKeyof;
    parents?: (string | KeyKeyof)[] | KeyKeyof;
    users?: (number | KeyKeyof)[] | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    roles?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreObjectattribute {
    object_type?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    key?: string | KeyKeyof;
    label?: string | KeyKeyof;
    regex?: string | KeyKeyof;
    type?: ("text" | "number" | "boolean") | KeyKeyof;
    group?: string | KeyKeyof;
    managed?: (string | null) | KeyKeyof;
    is_unique?: boolean | KeyKeyof;
    is_required?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreToken {
    managed?: (string | null) | KeyKeyof;
    identifier?: string | KeyKeyof;
    intent?: ("verification" | "api" | "recovery" | "app_password") | KeyKeyof;
    user?: number | KeyKeyof;
    description?: string | KeyKeyof;
    expires?: (string | null) | KeyKeyof;
    expiring?: boolean | KeyKeyof;
    key?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCoreUser {
    username?: string | KeyKeyof;
    name?: string | KeyKeyof;
    is_active?: boolean | KeyKeyof;
    last_login?: (string | null) | KeyKeyof;
    groups?: (string | KeyKeyof)[] | KeyKeyof;
    roles?: (string | KeyKeyof)[] | KeyKeyof;
    email?: string | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    path?: string | KeyKeyof;
    type?: ("internal" | "external" | "service_account" | "internal_service_account") | KeyKeyof;
    password?: (string | null) | KeyKeyof;
    password_hash?: (string | null) | KeyKeyof;
    permissions?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikCryptoCertificatekeypair {
    name?: string | KeyKeyof;
    certificate_data?: string | KeyKeyof;
    key_data?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsAgentAgentconnector {
    connector_uuid?: string | KeyKeyof;
    name?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    snapshot_expiry?: string | KeyKeyof;
    auth_session_duration?: string | KeyKeyof;
    auth_terminate_session_on_expiry?: boolean | KeyKeyof;
    refresh_interval?: string | KeyKeyof;
    authorization_flow?: (string | null) | KeyKeyof;
    nss_uid_offset?: number | KeyKeyof;
    nss_gid_offset?: number | KeyKeyof;
    challenge_key?: (string | null) | KeyKeyof;
    challenge_idle_timeout?: string | KeyKeyof;
    challenge_trigger_check_in?: boolean | KeyKeyof;
    jwt_federation_providers?: (number | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsAgentAgentdeviceuserbinding {
    policy?: (string | null) | KeyKeyof;
    group?: (string | null) | KeyKeyof;
    user?: (number | null) | KeyKeyof;
    target?: string | KeyKeyof;
    negate?: boolean | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    order?: number | KeyKeyof;
    timeout?: number | KeyKeyof;
    failure_result?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsAgentEnrollmenttoken {
    device_group?: (string | null) | KeyKeyof;
    connector?: string | KeyKeyof;
    name?: string | KeyKeyof;
    expiring?: boolean | KeyKeyof;
    expires?: (string | null) | KeyKeyof;
    key?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsDeviceaccessgroup {
    name?: string | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsDeviceuserbinding {
    policy?: (string | null) | KeyKeyof;
    group?: (string | null) | KeyKeyof;
    user?: (number | null) | KeyKeyof;
    target?: string | KeyKeyof;
    negate?: boolean | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    order?: number | KeyKeyof;
    timeout?: number | KeyKeyof;
    failure_result?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsEndpointstage {
    name?: string | KeyKeyof;
    connector?: string | KeyKeyof;
    mode?: ("optional" | "required") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikAgentsAgent {
    username?: string | KeyKeyof;
    name?: string | KeyKeyof;
    is_active?: boolean | KeyKeyof;
    last_login?: (string | null) | KeyKeyof;
    email?: string | KeyKeyof;
    attributes?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    expiring?: boolean | KeyKeyof;
    expires?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsFleetFleetconnector {
    connector_uuid?: string | KeyKeyof;
    name?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    url?: string | KeyKeyof;
    token?: string | KeyKeyof;
    headers_mapping?: (string | null) | KeyKeyof;
    map_users?: boolean | KeyKeyof;
    map_teams_access_group?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsGoogleChromeGooglechromeconnector {
    connector_uuid?: string | KeyKeyof;
    name?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    credentials?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEndpointsConnectorsMicrosoftIntuneMicrosoftintuneconnector {
    connector_uuid?: string | KeyKeyof;
    name?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    client_id?: string | KeyKeyof;
    client_secret?: string | KeyKeyof;
    tenant_id?: string | KeyKeyof;
    certificate_authorities?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikLifecycleUserexpirationrule {
    pk?: string | KeyKeyof;
    name?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    activity_basis?: ("last_login" | "successful_events") | KeyKeyof;
    group?: (string | null) | KeyKeyof;
    user_types?:
        | (("internal" | "external" | "service_account" | "internal_service_account") | KeyKeyof)[]
        | KeyKeyof;
    inactivity_duration?: string | KeyKeyof;
    action?: ("deactivate" | "delete") | KeyKeyof;
    revoke_sessions?: boolean | KeyKeyof;
    revoke_tokens?: boolean | KeyKeyof;
    warn_before?: (string | null) | KeyKeyof;
    notification_transports?: (string | KeyKeyof)[] | KeyKeyof;
    exclude_superusers?: boolean | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikLifecycleUseroffboarding {
    user?: number | KeyKeyof;
    scheduled_at?: string | KeyKeyof;
    action?: ("deactivate" | "delete") | KeyKeyof;
    revoke_sessions?: boolean | KeyKeyof;
    revoke_tokens?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikLifecycleLifecycleiteration {
    content_type?:
        | ("authentik_core.application" | "authentik_core.group" | "authentik_rbac.role")
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikLifecycleLifecyclerule {
    name?: string | KeyKeyof;
    content_type?:
        | ("authentik_core.application" | "authentik_core.group" | "authentik_rbac.role")
        | KeyKeyof;
    object_id?: (string | null) | KeyKeyof;
    interval?: string | KeyKeyof;
    grace_period?: string | KeyKeyof;
    reviewer_groups?: (string | KeyKeyof)[] | KeyKeyof;
    min_reviewers?: number | KeyKeyof;
    min_reviewers_is_per_group?: boolean | KeyKeyof;
    reviewers?: (string | KeyKeyof)[] | KeyKeyof;
    notification_transports?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikLifecycleReview {
    iteration?: string | KeyKeyof;
    note?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEnterpriseLicense {
    key?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesUniquePasswordUniquepasswordpolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    password_field?: string | KeyKeyof;
    num_historical_passwords?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovider {
    name?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    property_mappings_group?: (string | KeyKeyof)[] | KeyKeyof;
    delegated_subject?: string | KeyKeyof;
    credentials?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    scopes?: string | KeyKeyof;
    exclude_users_service_account?: boolean | KeyKeyof;
    group_filters?: (string | KeyKeyof)[] | KeyKeyof;
    user_delete_action?: ("do_nothing" | "delete" | "suspend") | KeyKeyof;
    group_delete_action?: ("do_nothing" | "delete" | "suspend") | KeyKeyof;
    default_group_email_domain?: string | KeyKeyof;
    sync_page_size?: number | KeyKeyof;
    sync_page_timeout?: string | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    discovery_enabled?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersGoogleWorkspaceGoogleworkspaceprovidermapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovider {
    name?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    property_mappings_group?: (string | KeyKeyof)[] | KeyKeyof;
    client_id?: string | KeyKeyof;
    client_secret?: string | KeyKeyof;
    tenant_id?: string | KeyKeyof;
    exclude_users_service_account?: boolean | KeyKeyof;
    group_filters?: (string | KeyKeyof)[] | KeyKeyof;
    user_delete_action?: ("do_nothing" | "delete" | "suspend") | KeyKeyof;
    group_delete_action?: ("do_nothing" | "delete" | "suspend") | KeyKeyof;
    sync_page_size?: number | KeyKeyof;
    discovery_enabled?: boolean | KeyKeyof;
    sync_page_timeout?: string | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersMicrosoftEntraMicrosoftentraprovidermapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersSsfSsfprovider {
    name?: string | KeyKeyof;
    signing_key?: string | KeyKeyof;
    oidc_auth_providers?: (number | KeyKeyof)[] | KeyKeyof;
    event_retention?: string | KeyKeyof;
    push_verify_certificates?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersWsFederationWsfederationprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    reply_url?: string | KeyKeyof;
    wtrealm?: string | KeyKeyof;
    assertion_valid_not_before?: string | KeyKeyof;
    assertion_valid_not_on_or_after?: string | KeyKeyof;
    session_valid_not_on_or_after?: string | KeyKeyof;
    name_id_mapping?: (string | null) | KeyKeyof;
    authn_context_class_ref_mapping?: (string | null) | KeyKeyof;
    saml_version?: ("1.1" | "2.0") | KeyKeyof;
    digest_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#sha1"
              | "http://www.w3.org/2001/04/xmlenc#sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#sha384"
              | "http://www.w3.org/2001/04/xmlenc#sha512"
          )
        | KeyKeyof;
    signature_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha512"
              | "http://www.w3.org/2000/09/xmldsig#dsa-sha1"
          )
        | KeyKeyof;
    signing_kp?: (string | null) | KeyKeyof;
    encryption_kp?: (string | null) | KeyKeyof;
    encryption_algorithm?:
        | (
              | "http://www.w3.org/2001/04/xmlenc#aes128-cbc"
              | "http://www.w3.org/2001/04/xmlenc#aes256-cbc"
              | "http://www.w3.org/2009/xmlenc11#aes128-gcm"
              | "http://www.w3.org/2009/xmlenc11#aes256-gcm"
          )
        | KeyKeyof;
    sign_assertion?: boolean | KeyKeyof;
    sign_logout_request?: boolean | KeyKeyof;
    default_name_id_policy?:
        | (
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:X509SubjectName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:WindowsDomainQualifiedName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
          )
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikReportsDataexport {
    query_params?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRequestsGrantrequest {
    requester_data?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    fulfiller_data?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    expires?: (string | null) | KeyKeyof;
    uuid?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRequestsRequestrule {
    uuid?: string | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    name?: string | KeyKeyof;
    notification_transports?: (string | KeyKeyof)[] | KeyKeyof;
    notification_mode?: ("all" | "direct" | "random_min_reviewers") | KeyKeyof;
    min_reviewers?: number | KeyKeyof;
    min_reviewers_is_per_group?: boolean | KeyKeyof;
    request_flow?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRequestsRequestrulebinding {
    uuid?: string | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    rule?: string | KeyKeyof;
    target?: string | KeyKeyof;
    expiry_pending?: string | KeyKeyof;
    expiry_granted_max?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRequestsRequestrulechildbinding {
    uuid?: string | KeyKeyof;
    binding?: string | KeyKeyof;
    target?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAccountLockdownAccountlockdownstage {
    name?: string | KeyKeyof;
    deactivate_user?: boolean | KeyKeyof;
    set_unusable_password?: boolean | KeyKeyof;
    delete_sessions?: boolean | KeyKeyof;
    revoke_tokens?: boolean | KeyKeyof;
    self_service_completion_flow?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorEndpointGdtcAuthenticatorendpointgdtcstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    credentials?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesMtlsMutualtlsstage {
    name?: string | KeyKeyof;
    mode?: ("optional" | "required") | KeyKeyof;
    certificate_authorities?: (string | KeyKeyof)[] | KeyKeyof;
    cert_attribute?: ("subject" | "common_name" | "email") | KeyKeyof;
    user_attribute?: ("username" | "email") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesSourceSourcestage {
    name?: string | KeyKeyof;
    source?: string | KeyKeyof;
    resume_timeout?: string | KeyKeyof;
    resume_on_match_failures?: ("missing_property" | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEventsEvent {
    user?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    action?:
        | (
              | "login"
              | "login_failed"
              | "logout"
              | "user_write"
              | "user_offboarded"
              | "user_expiration_warning"
              | "suspicious_request"
              | "password_set"
              | "authenticator_locked"
              | "authenticator_unlocked"
              | "required_action_completed"
              | "secret_view"
              | "secret_rotate"
              | "invitation_used"
              | "authorize_application"
              | "source_linked"
              | "impersonation_started"
              | "impersonation_ended"
              | "flow_execution"
              | "policy_execution"
              | "policy_exception"
              | "property_mapping_exception"
              | "system_task_execution"
              | "system_task_exception"
              | "system_exception"
              | "configuration_error"
              | "configuration_warning"
              | "model_created"
              | "model_updated"
              | "model_deleted"
              | "email_sent"
              | "update_available"
              | "export_ready"
              | "review_initiated"
              | "review_overdue"
              | "review_attested"
              | "review_completed"
              | "access_request_created"
              | "access_request_approved"
              | "access_request_denied"
              | "access_request_revoked"
              | "custom_"
          )
        | KeyKeyof;
    app?: string | KeyKeyof;
    context?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    client_ip?: (string | null) | KeyKeyof;
    expires?: string | KeyKeyof;
    brand?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEventsNotification {
    hyperlink?: (string | null) | KeyKeyof;
    hyperlink_label?: (string | null) | KeyKeyof;
    event?:
        | {
              user?:
                  | {
                        [k: string]: unknown;
                    }
                  | KeyKeyof;
              action:
                  | (
                        | "login"
                        | "login_failed"
                        | "logout"
                        | "user_write"
                        | "user_offboarded"
                        | "user_expiration_warning"
                        | "suspicious_request"
                        | "password_set"
                        | "authenticator_locked"
                        | "authenticator_unlocked"
                        | "required_action_completed"
                        | "secret_view"
                        | "secret_rotate"
                        | "invitation_used"
                        | "authorize_application"
                        | "source_linked"
                        | "impersonation_started"
                        | "impersonation_ended"
                        | "flow_execution"
                        | "policy_execution"
                        | "policy_exception"
                        | "property_mapping_exception"
                        | "system_task_execution"
                        | "system_task_exception"
                        | "system_exception"
                        | "configuration_error"
                        | "configuration_warning"
                        | "model_created"
                        | "model_updated"
                        | "model_deleted"
                        | "email_sent"
                        | "update_available"
                        | "export_ready"
                        | "review_initiated"
                        | "review_overdue"
                        | "review_attested"
                        | "review_completed"
                        | "access_request_created"
                        | "access_request_approved"
                        | "access_request_denied"
                        | "access_request_revoked"
                        | "custom_"
                    )
                  | KeyKeyof;
              app: string | KeyKeyof;
              context?:
                  | {
                        [k: string]: unknown;
                    }
                  | KeyKeyof;
              client_ip?: (string | null) | KeyKeyof;
              expires?: string | KeyKeyof;
              brand?:
                  | {
                        [k: string]: unknown;
                    }
                  | KeyKeyof;
              [k: string]: unknown;
          }
        | KeyKeyof;
    seen?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEventsNotificationrule {
    name?: string | KeyKeyof;
    transports?: (string | KeyKeyof)[] | KeyKeyof;
    severity?: ("notice" | "warning" | "alert") | KeyKeyof;
    destination_group?: (string | null) | KeyKeyof;
    destination_event_user?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEventsNotificationtransport {
    name?: string | KeyKeyof;
    mode?: ("local" | "webhook" | "webhook_slack" | "email") | KeyKeyof;
    webhook_url?: string | KeyKeyof;
    webhook_ca?: (string | null) | KeyKeyof;
    webhook_mapping_body?: (string | null) | KeyKeyof;
    webhook_mapping_headers?: (string | null) | KeyKeyof;
    email_subject_prefix?: string | KeyKeyof;
    email_template?: string | KeyKeyof;
    send_once?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikEventsNotificationwebhookmapping {
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikFlowsFlow {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    title?: string | KeyKeyof;
    designation?:
        | (
              | "authentication"
              | "authorization"
              | "invalidation"
              | "enrollment"
              | "unenrollment"
              | "recovery"
              | "stage_configuration"
          )
        | KeyKeyof;
    background?: string | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    compatibility_mode?: boolean | KeyKeyof;
    layout?:
        | (
              | "stacked"
              | "content_left"
              | "content_right"
              | "sidebar_left"
              | "sidebar_right"
              | "sidebar_left_frame_background"
              | "sidebar_right_frame_background"
          )
        | KeyKeyof;
    denied_action?: ("message_continue" | "message" | "continue") | KeyKeyof;
    authentication?:
        | (
              | "none"
              | "require_authenticated"
              | "require_unauthenticated"
              | "require_superuser"
              | "require_redirect"
              | "require_outpost"
              | "require_token"
          )
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikFlowsFlowstagebinding {
    target?: string | KeyKeyof;
    stage?: string | KeyKeyof;
    evaluate_on_plan?: boolean | KeyKeyof;
    re_evaluate_policies?: boolean | KeyKeyof;
    order?: number | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    invalid_response_action?: ("retry" | "restart" | "restart_with_context") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikOutpostsDockerserviceconnection {
    name?: string | KeyKeyof;
    local?: boolean | KeyKeyof;
    url?: string | KeyKeyof;
    tls_verification?: (string | null) | KeyKeyof;
    tls_authentication?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikOutpostsKubernetesserviceconnection {
    name?: string | KeyKeyof;
    local?: boolean | KeyKeyof;
    kubeconfig?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    verify_ssl?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikOutpostsOutpost {
    name?: string | KeyKeyof;
    type?: ("proxy" | "ldap" | "radius" | "rac") | KeyKeyof;
    providers?: (number | KeyKeyof)[] | KeyKeyof;
    service_connection?: (string | null) | KeyKeyof;
    config?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    managed?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesDummyDummypolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    result?: boolean | KeyKeyof;
    wait_min?: number | KeyKeyof;
    wait_max?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesEventMatcherEventmatcherpolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    action?:
        | (
              | null
              | "login"
              | "login_failed"
              | "logout"
              | "user_write"
              | "user_offboarded"
              | "user_expiration_warning"
              | "suspicious_request"
              | "password_set"
              | "authenticator_locked"
              | "authenticator_unlocked"
              | "required_action_completed"
              | "secret_view"
              | "secret_rotate"
              | "invitation_used"
              | "authorize_application"
              | "source_linked"
              | "impersonation_started"
              | "impersonation_ended"
              | "flow_execution"
              | "policy_execution"
              | "policy_exception"
              | "property_mapping_exception"
              | "system_task_execution"
              | "system_task_exception"
              | "system_exception"
              | "configuration_error"
              | "configuration_warning"
              | "model_created"
              | "model_updated"
              | "model_deleted"
              | "email_sent"
              | "update_available"
              | "export_ready"
              | "review_initiated"
              | "review_overdue"
              | "review_attested"
              | "review_completed"
              | "access_request_created"
              | "access_request_approved"
              | "access_request_denied"
              | "access_request_revoked"
              | "custom_"
          )
        | KeyKeyof;
    client_ip?: (string | null) | KeyKeyof;
    app?:
        | (
              | null
              | "authentik.commands"
              | "authentik.tasks"
              | "authentik.admin"
              | "authentik.api"
              | "authentik.core"
              | "authentik.crypto"
              | "authentik.endpoints"
              | "authentik.endpoints.connectors.agent"
              | "authentik.enterprise"
              | "authentik.events"
              | "authentik.admin.files"
              | "authentik.flows"
              | "authentik.outposts"
              | "authentik.policies.dummy"
              | "authentik.policies.event_matcher"
              | "authentik.policies.expiry"
              | "authentik.policies.expression"
              | "authentik.policies.geoip"
              | "authentik.policies.password"
              | "authentik.policies.reputation"
              | "authentik.policies"
              | "authentik.providers.ldap"
              | "authentik.providers.oauth2"
              | "authentik.providers.proxy"
              | "authentik.providers.rac"
              | "authentik.providers.radius"
              | "authentik.providers.saml"
              | "authentik.providers.scim"
              | "authentik.rbac"
              | "authentik.recovery"
              | "authentik.sources.kerberos"
              | "authentik.sources.ldap"
              | "authentik.sources.oauth"
              | "authentik.sources.plex"
              | "authentik.sources.saml"
              | "authentik.sources.scim"
              | "authentik.sources.telegram"
              | "authentik.stages.authenticator"
              | "authentik.stages.authenticator_duo"
              | "authentik.stages.authenticator_email"
              | "authentik.stages.authenticator_sms"
              | "authentik.stages.authenticator_static"
              | "authentik.stages.authenticator_totp"
              | "authentik.stages.authenticator_validate"
              | "authentik.stages.authenticator_webauthn"
              | "authentik.stages.captcha"
              | "authentik.stages.consent"
              | "authentik.stages.deny"
              | "authentik.stages.dummy"
              | "authentik.stages.email"
              | "authentik.stages.identification"
              | "authentik.stages.invitation"
              | "authentik.stages.password"
              | "authentik.stages.prompt"
              | "authentik.stages.redirect"
              | "authentik.stages.user_delete"
              | "authentik.stages.user_login"
              | "authentik.stages.user_logout"
              | "authentik.stages.user_write"
              | "authentik.tasks.schedules"
              | "authentik.tenants"
              | "authentik.brands"
              | "authentik.blueprints"
              | "authentik.enterprise.agents"
              | "authentik.enterprise.audit"
              | "authentik.enterprise.endpoints.connectors.agent"
              | "authentik.enterprise.endpoints.connectors.fleet"
              | "authentik.enterprise.endpoints.connectors.google_chrome"
              | "authentik.enterprise.endpoints.connectors.microsoft_intune"
              | "authentik.enterprise.lifecycle"
              | "authentik.enterprise.policies.unique_password"
              | "authentik.enterprise.providers.google_workspace"
              | "authentik.enterprise.providers.microsoft_entra"
              | "authentik.enterprise.providers.radius"
              | "authentik.enterprise.providers.scim"
              | "authentik.enterprise.providers.ssf"
              | "authentik.enterprise.providers.ws_federation"
              | "authentik.enterprise.reports"
              | "authentik.enterprise.requests"
              | "authentik.enterprise.stages.account_lockdown"
              | "authentik.enterprise.stages.authenticator_endpoint_gdtc"
              | "authentik.enterprise.stages.mtls"
              | "authentik.enterprise.stages.source"
          )
        | KeyKeyof;
    model?:
        | (
              | null
              | "authentik_core.group"
              | "authentik_core.user"
              | "authentik_core.application"
              | "authentik_core.applicationentitlement"
              | "authentik_core.token"
              | "authentik_core.objectattribute"
              | "authentik_core.actor"
              | "authentik_crypto.certificatekeypair"
              | "authentik_endpoints.deviceuserbinding"
              | "authentik_endpoints.deviceaccessgroup"
              | "authentik_endpoints.endpointstage"
              | "authentik_endpoints_connectors_agent.agentconnector"
              | "authentik_endpoints_connectors_agent.agentdeviceuserbinding"
              | "authentik_endpoints_connectors_agent.enrollmenttoken"
              | "authentik_enterprise.license"
              | "authentik_events.event"
              | "authentik_events.notificationtransport"
              | "authentik_events.notification"
              | "authentik_events.notificationrule"
              | "authentik_events.notificationwebhookmapping"
              | "authentik_flows.flow"
              | "authentik_flows.flowstagebinding"
              | "authentik_outposts.dockerserviceconnection"
              | "authentik_outposts.kubernetesserviceconnection"
              | "authentik_outposts.outpost"
              | "authentik_policies_dummy.dummypolicy"
              | "authentik_policies_event_matcher.eventmatcherpolicy"
              | "authentik_policies_expiry.passwordexpirypolicy"
              | "authentik_policies_expression.expressionpolicy"
              | "authentik_policies_geoip.geoippolicy"
              | "authentik_policies_password.passwordpolicy"
              | "authentik_policies_reputation.reputationpolicy"
              | "authentik_policies.policybinding"
              | "authentik_providers_ldap.ldapprovider"
              | "authentik_providers_oauth2.scopemapping"
              | "authentik_providers_oauth2.oauth2provider"
              | "authentik_providers_oauth2.oauth2dynamicclientregistration"
              | "authentik_providers_proxy.proxyprovider"
              | "authentik_providers_rac.racprovider"
              | "authentik_providers_rac.racpropertymapping"
              | "authentik_providers_radius.radiusprovider"
              | "authentik_providers_radius.radiusproviderpropertymapping"
              | "authentik_providers_saml.samlprovider"
              | "authentik_providers_saml.samlpropertymapping"
              | "authentik_providers_scim.scimprovider"
              | "authentik_providers_scim.scimmapping"
              | "authentik_rbac.role"
              | "authentik_rbac.initialpermissions"
              | "authentik_rbac.custompermission"
              | "authentik_rbac.permissioncheck"
              | "authentik_sources_kerberos.kerberossource"
              | "authentik_sources_kerberos.kerberossourcepropertymapping"
              | "authentik_sources_kerberos.userkerberossourceconnection"
              | "authentik_sources_kerberos.groupkerberossourceconnection"
              | "authentik_sources_ldap.ldapsource"
              | "authentik_sources_ldap.ldapsourcepropertymapping"
              | "authentik_sources_ldap.userldapsourceconnection"
              | "authentik_sources_ldap.groupldapsourceconnection"
              | "authentik_sources_oauth.oauthsource"
              | "authentik_sources_oauth.oauthsourcepropertymapping"
              | "authentik_sources_oauth.useroauthsourceconnection"
              | "authentik_sources_oauth.groupoauthsourceconnection"
              | "authentik_sources_plex.plexsource"
              | "authentik_sources_plex.plexsourcepropertymapping"
              | "authentik_sources_plex.userplexsourceconnection"
              | "authentik_sources_plex.groupplexsourceconnection"
              | "authentik_sources_saml.samlsource"
              | "authentik_sources_saml.samlsourcepropertymapping"
              | "authentik_sources_saml.usersamlsourceconnection"
              | "authentik_sources_saml.groupsamlsourceconnection"
              | "authentik_sources_scim.scimsource"
              | "authentik_sources_scim.scimsourcepropertymapping"
              | "authentik_sources_telegram.telegramsource"
              | "authentik_sources_telegram.telegramsourcepropertymapping"
              | "authentik_sources_telegram.usertelegramsourceconnection"
              | "authentik_sources_telegram.grouptelegramsourceconnection"
              | "authentik_stages_authenticator_duo.authenticatorduostage"
              | "authentik_stages_authenticator_duo.duodevice"
              | "authentik_stages_authenticator_email.authenticatoremailstage"
              | "authentik_stages_authenticator_email.emaildevice"
              | "authentik_stages_authenticator_sms.authenticatorsmsstage"
              | "authentik_stages_authenticator_sms.smsdevice"
              | "authentik_stages_authenticator_static.authenticatorstaticstage"
              | "authentik_stages_authenticator_static.staticdevice"
              | "authentik_stages_authenticator_totp.authenticatortotpstage"
              | "authentik_stages_authenticator_totp.totpdevice"
              | "authentik_stages_authenticator_validate.authenticatorvalidatestage"
              | "authentik_stages_authenticator_webauthn.authenticatorwebauthnstage"
              | "authentik_stages_authenticator_webauthn.webauthndevice"
              | "authentik_stages_captcha.captchastage"
              | "authentik_stages_consent.consentstage"
              | "authentik_stages_deny.denystage"
              | "authentik_stages_dummy.dummystage"
              | "authentik_stages_email.emailstage"
              | "authentik_stages_identification.identificationstage"
              | "authentik_stages_invitation.invitationstage"
              | "authentik_stages_invitation.invitation"
              | "authentik_stages_password.passwordstage"
              | "authentik_stages_prompt.prompt"
              | "authentik_stages_prompt.promptstage"
              | "authentik_stages_redirect.redirectstage"
              | "authentik_stages_user_delete.userdeletestage"
              | "authentik_stages_user_login.userloginstage"
              | "authentik_stages_user_logout.userlogoutstage"
              | "authentik_stages_user_write.userwritestage"
              | "authentik_tasks_schedules.schedule"
              | "authentik_brands.brand"
              | "authentik_blueprints.blueprintinstance"
              | "authentik_agents.agent"
              | "authentik_endpoints_connectors_fleet.fleetconnector"
              | "authentik_endpoints_connectors_google_chrome.googlechromeconnector"
              | "authentik_endpoints_connectors_microsoft_intune.microsoftintuneconnector"
              | "authentik_lifecycle.lifecyclerule"
              | "authentik_lifecycle.lifecycleiteration"
              | "authentik_lifecycle.review"
              | "authentik_lifecycle.useroffboarding"
              | "authentik_lifecycle.userexpirationrule"
              | "authentik_policies_unique_password.uniquepasswordpolicy"
              | "authentik_providers_google_workspace.googleworkspaceprovider"
              | "authentik_providers_google_workspace.googleworkspaceprovidermapping"
              | "authentik_providers_microsoft_entra.microsoftentraprovider"
              | "authentik_providers_microsoft_entra.microsoftentraprovidermapping"
              | "authentik_providers_ssf.ssfprovider"
              | "authentik_providers_ws_federation.wsfederationprovider"
              | "authentik_reports.dataexport"
              | "authentik_requests.requestrulechildbinding"
              | "authentik_requests.requestrulebinding"
              | "authentik_requests.requestrule"
              | "authentik_requests.grantrequest"
              | "authentik_stages_account_lockdown.accountlockdownstage"
              | "authentik_stages_authenticator_endpoint_gdtc.authenticatorendpointgdtcstage"
              | "authentik_stages_mtls.mutualtlsstage"
              | "authentik_stages_source.sourcestage"
          )
        | KeyKeyof;
    query?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesExpiryPasswordexpirypolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    days?: number | KeyKeyof;
    deny_only?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesExpressionExpressionpolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesGeoipGeoippolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    asns?: (number | KeyKeyof)[] | KeyKeyof;
    countries?:
        | (
              | (
                    | ""
                    | "AF"
                    | "AX"
                    | "AL"
                    | "DZ"
                    | "AS"
                    | "AD"
                    | "AO"
                    | "AI"
                    | "AQ"
                    | "AG"
                    | "AR"
                    | "AM"
                    | "AW"
                    | "AU"
                    | "AT"
                    | "AZ"
                    | "BS"
                    | "BH"
                    | "BD"
                    | "BB"
                    | "BY"
                    | "BE"
                    | "BZ"
                    | "BJ"
                    | "BM"
                    | "BT"
                    | "BO"
                    | "BQ"
                    | "BA"
                    | "BW"
                    | "BV"
                    | "BR"
                    | "IO"
                    | "BN"
                    | "BG"
                    | "BF"
                    | "BI"
                    | "CV"
                    | "KH"
                    | "CM"
                    | "CA"
                    | "KY"
                    | "CF"
                    | "TD"
                    | "CL"
                    | "CN"
                    | "CX"
                    | "CC"
                    | "CO"
                    | "KM"
                    | "CG"
                    | "CK"
                    | "CR"
                    | "CI"
                    | "HR"
                    | "CU"
                    | "CW"
                    | "CY"
                    | "CZ"
                    | "CD"
                    | "DK"
                    | "DJ"
                    | "DM"
                    | "DO"
                    | "EC"
                    | "EG"
                    | "SV"
                    | "GQ"
                    | "ER"
                    | "EE"
                    | "SZ"
                    | "ET"
                    | "FK"
                    | "FO"
                    | "FJ"
                    | "FI"
                    | "FR"
                    | "GF"
                    | "PF"
                    | "TF"
                    | "GA"
                    | "GM"
                    | "GE"
                    | "DE"
                    | "GH"
                    | "GI"
                    | "GR"
                    | "GL"
                    | "GD"
                    | "GP"
                    | "GU"
                    | "GT"
                    | "GG"
                    | "GN"
                    | "GW"
                    | "GY"
                    | "HT"
                    | "HM"
                    | "HN"
                    | "HK"
                    | "HU"
                    | "IS"
                    | "IN"
                    | "ID"
                    | "IR"
                    | "IQ"
                    | "IE"
                    | "IM"
                    | "IL"
                    | "IT"
                    | "JM"
                    | "JP"
                    | "JE"
                    | "JO"
                    | "KZ"
                    | "KE"
                    | "KI"
                    | "KW"
                    | "KG"
                    | "LA"
                    | "LV"
                    | "LB"
                    | "LS"
                    | "LR"
                    | "LY"
                    | "LI"
                    | "LT"
                    | "LU"
                    | "MO"
                    | "MG"
                    | "MW"
                    | "MY"
                    | "MV"
                    | "ML"
                    | "MT"
                    | "MH"
                    | "MQ"
                    | "MR"
                    | "MU"
                    | "YT"
                    | "MX"
                    | "FM"
                    | "MD"
                    | "MC"
                    | "MN"
                    | "ME"
                    | "MS"
                    | "MA"
                    | "MZ"
                    | "MM"
                    | "NA"
                    | "NR"
                    | "NP"
                    | "NL"
                    | "NC"
                    | "NZ"
                    | "NI"
                    | "NE"
                    | "NG"
                    | "NU"
                    | "NF"
                    | "KP"
                    | "MK"
                    | "MP"
                    | "NO"
                    | "OM"
                    | "PK"
                    | "PW"
                    | "PS"
                    | "PA"
                    | "PG"
                    | "PY"
                    | "PE"
                    | "PH"
                    | "PN"
                    | "PL"
                    | "PT"
                    | "PR"
                    | "QA"
                    | "RE"
                    | "RO"
                    | "RU"
                    | "RW"
                    | "BL"
                    | "SH"
                    | "KN"
                    | "LC"
                    | "MF"
                    | "PM"
                    | "VC"
                    | "WS"
                    | "SM"
                    | "ST"
                    | "SA"
                    | "SN"
                    | "RS"
                    | "SC"
                    | "SL"
                    | "SG"
                    | "SX"
                    | "SK"
                    | "SI"
                    | "SB"
                    | "SO"
                    | "ZA"
                    | "GS"
                    | "KR"
                    | "SS"
                    | "ES"
                    | "LK"
                    | "SD"
                    | "SR"
                    | "SJ"
                    | "SE"
                    | "CH"
                    | "SY"
                    | "TW"
                    | "TJ"
                    | "TZ"
                    | "TH"
                    | "TL"
                    | "TG"
                    | "TK"
                    | "TO"
                    | "TT"
                    | "TN"
                    | "TR"
                    | "TM"
                    | "TC"
                    | "TV"
                    | "UG"
                    | "UA"
                    | "AE"
                    | "GB"
                    | "UM"
                    | "US"
                    | "UY"
                    | "UZ"
                    | "VU"
                    | "VA"
                    | "VE"
                    | "VN"
                    | "VG"
                    | "VI"
                    | "WF"
                    | "EH"
                    | "YE"
                    | "ZM"
                    | "ZW"
                )
              | KeyKeyof
          )[]
        | KeyKeyof;
    check_history_distance?: boolean | KeyKeyof;
    history_max_distance_km?: number | KeyKeyof;
    distance_tolerance_km?: number | KeyKeyof;
    history_login_count?: number | KeyKeyof;
    check_impossible_travel?: boolean | KeyKeyof;
    impossible_tolerance_km?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesPolicybinding {
    policy?: (string | null) | KeyKeyof;
    group?: (string | null) | KeyKeyof;
    user?: (number | null) | KeyKeyof;
    target?: string | KeyKeyof;
    negate?: boolean | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    order?: number | KeyKeyof;
    timeout?: number | KeyKeyof;
    failure_result?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesPasswordPasswordpolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    password_field?: string | KeyKeyof;
    amount_digits?: number | KeyKeyof;
    amount_uppercase?: number | KeyKeyof;
    amount_lowercase?: number | KeyKeyof;
    amount_symbols?: number | KeyKeyof;
    length_min?: number | KeyKeyof;
    symbol_charset?: string | KeyKeyof;
    error_message?: string | KeyKeyof;
    check_static_rules?: boolean | KeyKeyof;
    check_have_i_been_pwned?: boolean | KeyKeyof;
    check_zxcvbn?: boolean | KeyKeyof;
    hibp_allowed_count?: number | KeyKeyof;
    zxcvbn_score_threshold?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikPoliciesReputationReputationpolicy {
    name?: string | KeyKeyof;
    execution_logging?: boolean | KeyKeyof;
    check_ip?: boolean | KeyKeyof;
    check_username?: boolean | KeyKeyof;
    threshold?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersLdapLdapprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    base_dn?: string | KeyKeyof;
    certificate?: (string | null) | KeyKeyof;
    tls_server_name?: string | KeyKeyof;
    uid_start_number?: number | KeyKeyof;
    gid_start_number?: number | KeyKeyof;
    search_mode?: ("direct" | "cached") | KeyKeyof;
    bind_mode?: ("direct" | "cached") | KeyKeyof;
    mfa_support?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersOauth2Oauth2Dynamicclientregistration {
    provider?: number | KeyKeyof;
    default_application_group?: string | KeyKeyof;
    override_authorization_flow?: (string | null) | KeyKeyof;
    override_invalidation_flow?: (string | null) | KeyKeyof;
    override_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    access_token_validity?: string | KeyKeyof;
    refresh_token_validity?: string | KeyKeyof;
    allowed_grant_types?:
        | (
              | (
                    | "authorization_code"
                    | "implicit"
                    | "hybrid"
                    | "refresh_token"
                    | "client_credentials"
                    | "password"
                    | "urn:ietf:params:oauth:grant-type:device_code"
                    | "urn:ietf:params:oauth:grant-type:token-exchange"
                )
              | KeyKeyof
          )[]
        | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersOauth2Oauth2Provider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    client_type?: ("confidential" | "public") | KeyKeyof;
    grant_types?:
        | (
              | (
                    | "authorization_code"
                    | "implicit"
                    | "hybrid"
                    | "refresh_token"
                    | "client_credentials"
                    | "password"
                    | "urn:ietf:params:oauth:grant-type:device_code"
                    | "urn:ietf:params:oauth:grant-type:token-exchange"
                )
              | KeyKeyof
          )[]
        | KeyKeyof;
    client_id?: string | KeyKeyof;
    client_secret?: string | KeyKeyof;
    access_code_validity?: string | KeyKeyof;
    access_token_validity?: string | KeyKeyof;
    refresh_token_validity?: string | KeyKeyof;
    refresh_token_threshold?: string | KeyKeyof;
    refresh_token_revoke_family_on_reuse?: boolean | KeyKeyof;
    refresh_token_reuse_grace_period?: string | KeyKeyof;
    include_claims_in_id_token?: boolean | KeyKeyof;
    signing_key?: (string | null) | KeyKeyof;
    encryption_key?: (string | null) | KeyKeyof;
    redirect_uris?:
        | (
              | {
                    matching_mode: "strict" | "regex";
                    url: string;
                    redirect_uri_type?: "authorization" | "logout";
                    [k: string]: unknown;
                }
              | KeyKeyof
          )[]
        | KeyKeyof;
    logout_uri?: string | KeyKeyof;
    logout_method?: ("backchannel" | "frontchannel") | KeyKeyof;
    sub_mode?:
        | ("hashed_user_id" | "user_id" | "user_uuid" | "user_username" | "user_email" | "user_upn")
        | KeyKeyof;
    issuer_mode?: ("global" | "per_provider") | KeyKeyof;
    jwt_federation_sources?: (number | KeyKeyof)[] | KeyKeyof;
    jwt_federation_providers?: (number | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersOauth2Scopemapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    scope_name?: string | KeyKeyof;
    description?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersProxyProxyprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    internal_host?: string | KeyKeyof;
    external_host?: string | KeyKeyof;
    internal_host_ssl_validation?: boolean | KeyKeyof;
    certificate?: (string | null) | KeyKeyof;
    skip_path_regex?: string | KeyKeyof;
    basic_auth_enabled?: boolean | KeyKeyof;
    basic_auth_password_attribute?: string | KeyKeyof;
    basic_auth_user_attribute?: string | KeyKeyof;
    mode?: ("proxy" | "forward_single" | "forward_domain") | KeyKeyof;
    intercept_header_auth?: boolean | KeyKeyof;
    cookie_domain?: string | KeyKeyof;
    jwt_federation_sources?: (number | KeyKeyof)[] | KeyKeyof;
    jwt_federation_providers?: (number | KeyKeyof)[] | KeyKeyof;
    access_token_validity?: string | KeyKeyof;
    refresh_token_validity?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersRacRacpropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    static_settings?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersRacRacprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    settings?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    access_group?: (string | null) | KeyKeyof;
    maximum_connections?: number | KeyKeyof;
    auth_mode?: ("static" | "prompt") | KeyKeyof;
    connection_expiry?: string | KeyKeyof;
    delete_token_on_disconnect?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersRadiusRadiusprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    client_networks?: string | KeyKeyof;
    shared_secret?: string | KeyKeyof;
    mfa_support?: boolean | KeyKeyof;
    certificate?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersRadiusRadiusproviderpropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersSamlSamlpropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    saml_name?: string | KeyKeyof;
    friendly_name?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersSamlSamlprovider {
    name?: string | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    authorization_flow?: string | KeyKeyof;
    invalidation_flow?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    acs_url?: string | KeyKeyof;
    sls_url?: string | KeyKeyof;
    audience?: string | KeyKeyof;
    issuer_override?: string | KeyKeyof;
    assertion_valid_not_before?: string | KeyKeyof;
    assertion_valid_not_on_or_after?: string | KeyKeyof;
    session_valid_not_on_or_after?: string | KeyKeyof;
    name_id_mapping?: (string | null) | KeyKeyof;
    authn_context_class_ref_mapping?: (string | null) | KeyKeyof;
    digest_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#sha1"
              | "http://www.w3.org/2001/04/xmlenc#sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#sha384"
              | "http://www.w3.org/2001/04/xmlenc#sha512"
          )
        | KeyKeyof;
    signature_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha512"
              | "http://www.w3.org/2000/09/xmldsig#dsa-sha1"
          )
        | KeyKeyof;
    signing_kp?: (string | null) | KeyKeyof;
    verification_kp?: (string | null) | KeyKeyof;
    encryption_kp?: (string | null) | KeyKeyof;
    encryption_algorithm?:
        | (
              | "http://www.w3.org/2001/04/xmlenc#aes128-cbc"
              | "http://www.w3.org/2001/04/xmlenc#aes256-cbc"
              | "http://www.w3.org/2009/xmlenc11#aes128-gcm"
              | "http://www.w3.org/2009/xmlenc11#aes256-gcm"
          )
        | KeyKeyof;
    sign_assertion?: boolean | KeyKeyof;
    sign_response?: boolean | KeyKeyof;
    sign_logout_request?: boolean | KeyKeyof;
    sign_logout_response?: boolean | KeyKeyof;
    ignore_force_authn?: boolean | KeyKeyof;
    sp_binding?: ("redirect" | "post") | KeyKeyof;
    sls_binding?: ("redirect" | "post") | KeyKeyof;
    logout_method?: ("frontchannel_iframe" | "frontchannel_native" | "backchannel") | KeyKeyof;
    default_relay_state?: string | KeyKeyof;
    default_name_id_policy?:
        | (
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:X509SubjectName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:WindowsDomainQualifiedName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
          )
        | KeyKeyof;
    jwt_federation_providers?: (number | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersScimScimmapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikProvidersScimScimprovider {
    name?: string | KeyKeyof;
    property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    property_mappings_group?: (string | KeyKeyof)[] | KeyKeyof;
    url?: string | KeyKeyof;
    verify_certificates?: boolean | KeyKeyof;
    token?: string | KeyKeyof;
    auth_mode?: ("token" | "basic" | "oauth" | "oauth_interactive") | KeyKeyof;
    auth_basic_user?: string | KeyKeyof;
    auth_basic_password?: string | KeyKeyof;
    auth_oauth?: (number | null) | KeyKeyof;
    auth_oauth_params?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    compatibility_mode?:
        | ("default" | "aws" | "slack" | "sfdc" | "gitlab" | "webex" | "vcenter")
        | KeyKeyof;
    service_provider_config_cache_timeout?: string | KeyKeyof;
    exclude_users_service_account?: boolean | KeyKeyof;
    sync_page_size?: number | KeyKeyof;
    sync_page_timeout?: string | KeyKeyof;
    discovery_enabled?: boolean | KeyKeyof;
    group_filters?: (string | KeyKeyof)[] | KeyKeyof;
    dry_run?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRbacCustompermission {
    codename?: string | KeyKeyof;
    name?: string | KeyKeyof;
    model?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRbacInitialpermissions {
    name?: string | KeyKeyof;
    role?: string | KeyKeyof;
    permissions?: (number | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRbacPermissioncheck {
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    endpoints?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikRbacRole {
    name?: string | KeyKeyof;
    permissions?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesKerberosGroupkerberossourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesKerberosKerberossource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    group_matching_mode?: ("identifier" | "name_link" | "name_deny") | KeyKeyof;
    realm?: string | KeyKeyof;
    krb5_conf?: string | KeyKeyof;
    kadmin_type?: ("MIT" | "Heimdal") | KeyKeyof;
    sync_users?: boolean | KeyKeyof;
    sync_users_password?: boolean | KeyKeyof;
    sync_principal?: string | KeyKeyof;
    sync_password?: string | KeyKeyof;
    sync_keytab?: string | KeyKeyof;
    sync_ccache?: string | KeyKeyof;
    spnego_server_name?: string | KeyKeyof;
    spnego_keytab?: string | KeyKeyof;
    spnego_ccache?: string | KeyKeyof;
    password_login_update_internal_password?: boolean | KeyKeyof;
    sync_outgoing_trigger_mode?: ("none" | "immediate" | "deferred_end") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesKerberosKerberossourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesKerberosUserkerberossourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesLdapGroupldapsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesLdapLdapsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    server_uri?: string | KeyKeyof;
    peer_certificate?: (string | null) | KeyKeyof;
    client_certificate?: (string | null) | KeyKeyof;
    bind_cn?: string | KeyKeyof;
    bind_password?: string | KeyKeyof;
    service_bind_method?: ("simple" | "sasl_external") | KeyKeyof;
    start_tls?: boolean | KeyKeyof;
    sni?: boolean | KeyKeyof;
    base_dn?: string | KeyKeyof;
    additional_user_dn?: string | KeyKeyof;
    additional_group_dn?: string | KeyKeyof;
    user_object_filter?: string | KeyKeyof;
    group_object_filter?: string | KeyKeyof;
    group_membership_field?: string | KeyKeyof;
    user_membership_attribute?: string | KeyKeyof;
    object_uniqueness_field?: string | KeyKeyof;
    password_login_update_internal_password?: boolean | KeyKeyof;
    sync_users?: boolean | KeyKeyof;
    sync_users_password?: boolean | KeyKeyof;
    sync_groups?: boolean | KeyKeyof;
    sync_parent_group?: (string | null) | KeyKeyof;
    lookup_groups_from_user?: boolean | KeyKeyof;
    delete_not_found_objects?: boolean | KeyKeyof;
    sync_outgoing_trigger_mode?: ("none" | "immediate" | "deferred_end") | KeyKeyof;
    sync_group_hierarchy?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesLdapLdapsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesLdapUserldapsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesOauthGroupoauthsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesOauthOauthsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    group_matching_mode?: ("identifier" | "name_link" | "name_deny") | KeyKeyof;
    provider_type?:
        | (
              | "openidconnect"
              | "apple"
              | "discord"
              | "entraid"
              | "facebook"
              | "github"
              | "gitlab"
              | "google"
              | "mailcow"
              | "okta"
              | "patreon"
              | "reddit"
              | "slack"
              | "twitch"
              | "twitter"
              | "wechat"
          )
        | KeyKeyof;
    request_token_url?: (string | null) | KeyKeyof;
    authorization_url?: (string | null) | KeyKeyof;
    access_token_url?: (string | null) | KeyKeyof;
    profile_url?: (string | null) | KeyKeyof;
    pkce?: ("none" | "plain" | "S256") | KeyKeyof;
    consumer_key?: string | KeyKeyof;
    consumer_secret?: string | KeyKeyof;
    additional_scopes?: string | KeyKeyof;
    oidc_well_known_url?: string | KeyKeyof;
    oidc_jwks_url?: string | KeyKeyof;
    oidc_jwks?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    authorization_code_auth_method?: ("basic_auth" | "post_body") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesOauthOauthsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesOauthUseroauthsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    access_token?: (string | null) | KeyKeyof;
    expires?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesPlexGroupplexsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesPlexPlexsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    group_matching_mode?: ("identifier" | "name_link" | "name_deny") | KeyKeyof;
    client_id?: string | KeyKeyof;
    allowed_servers?: (string | KeyKeyof)[] | KeyKeyof;
    allow_friends?: boolean | KeyKeyof;
    plex_token?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesPlexPlexsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesPlexUserplexsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    plex_token?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesSamlGroupsamlsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesSamlSamlsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    group_matching_mode?: ("identifier" | "name_link" | "name_deny") | KeyKeyof;
    pre_authentication_flow?: string | KeyKeyof;
    issuer_override?: string | KeyKeyof;
    sso_url?: string | KeyKeyof;
    slo_url?: (string | null) | KeyKeyof;
    allow_idp_initiated?: boolean | KeyKeyof;
    force_authn?: boolean | KeyKeyof;
    name_id_policy?:
        | (
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:X509SubjectName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:WindowsDomainQualifiedName"
              | "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
              | "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
          )
        | KeyKeyof;
    binding_type?: ("REDIRECT" | "POST" | "POST_AUTO") | KeyKeyof;
    verification_kp?: (string | null) | KeyKeyof;
    signing_kp?: (string | null) | KeyKeyof;
    digest_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#sha1"
              | "http://www.w3.org/2001/04/xmlenc#sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#sha384"
              | "http://www.w3.org/2001/04/xmlenc#sha512"
          )
        | KeyKeyof;
    signature_algorithm?:
        | (
              | "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha1"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha384"
              | "http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha512"
              | "http://www.w3.org/2000/09/xmldsig#dsa-sha1"
          )
        | KeyKeyof;
    temporary_user_delete_after?: string | KeyKeyof;
    encryption_kp?: (string | null) | KeyKeyof;
    signed_assertion?: boolean | KeyKeyof;
    signed_response?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesSamlSamlsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesSamlUsersamlsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesScimScimsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesScimScimsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesTelegramGrouptelegramsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesTelegramTelegramsource {
    name?: string | KeyKeyof;
    slug?: string | KeyKeyof;
    enabled?: boolean | KeyKeyof;
    promoted?: boolean | KeyKeyof;
    authentication_flow?: (string | null) | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    user_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    group_property_mappings?: (string | KeyKeyof)[] | KeyKeyof;
    policy_engine_mode?: ("all" | "any") | KeyKeyof;
    user_matching_mode?:
        | ("identifier" | "email_link" | "email_deny" | "username_link" | "username_deny")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    icon?: string | KeyKeyof;
    bot_username?: string | KeyKeyof;
    bot_token?: string | KeyKeyof;
    request_message_access?: boolean | KeyKeyof;
    pre_authentication_flow?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesTelegramTelegramsourcepropertymapping {
    managed?: (string | null) | KeyKeyof;
    name?: string | KeyKeyof;
    expression?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikSourcesTelegramUsertelegramsourceconnection {
    source?: string | KeyKeyof;
    identifier?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorDuoAuthenticatorduostage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    client_id?: string | KeyKeyof;
    client_secret?: string | KeyKeyof;
    api_hostname?: string | KeyKeyof;
    admin_integration_key?: string | KeyKeyof;
    admin_secret_key?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorDuoDuodevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorEmailAuthenticatoremailstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    use_global_settings?: boolean | KeyKeyof;
    host?: string | KeyKeyof;
    port?: number | KeyKeyof;
    username?: string | KeyKeyof;
    password?: string | KeyKeyof;
    use_tls?: boolean | KeyKeyof;
    use_ssl?: boolean | KeyKeyof;
    timeout?: number | KeyKeyof;
    from_address?: string | KeyKeyof;
    subject?: string | KeyKeyof;
    token_expiry?: string | KeyKeyof;
    template?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorEmailEmaildevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorSmsAuthenticatorsmsstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    provider?: ("twilio" | "generic") | KeyKeyof;
    from_number?: string | KeyKeyof;
    account_sid?: string | KeyKeyof;
    auth?: string | KeyKeyof;
    auth_password?: string | KeyKeyof;
    auth_type?: ("basic" | "bearer") | KeyKeyof;
    verify_only?: boolean | KeyKeyof;
    mapping?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorSmsSmsdevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorStaticAuthenticatorstaticstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    token_count?: number | KeyKeyof;
    token_length?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorStaticStaticdevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorTotpAuthenticatortotpstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    digits?: ("6" | "8") | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorTotpTotpdevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorValidateAuthenticatorvalidatestage {
    name?: string | KeyKeyof;
    not_configured_action?: ("skip" | "deny" | "configure") | KeyKeyof;
    device_classes?:
        | (("static" | "totp" | "webauthn" | "duo" | "sms" | "email") | KeyKeyof)[]
        | KeyKeyof;
    configuration_stages?: (string | KeyKeyof)[] | KeyKeyof;
    last_auth_threshold?: string | KeyKeyof;
    webauthn_user_verification?: ("required" | "preferred" | "discouraged") | KeyKeyof;
    webauthn_hints?: (("security-key" | "client-device" | "hybrid") | KeyKeyof)[] | KeyKeyof;
    webauthn_additional_accepted_origins?: (string | KeyKeyof)[] | KeyKeyof;
    webauthn_allowed_device_types?: (string | KeyKeyof)[] | KeyKeyof;
    email_otp_throttling_factor?: number | KeyKeyof;
    sms_otp_throttling_factor?: number | KeyKeyof;
    totp_otp_throttling_factor?: number | KeyKeyof;
    static_otp_throttling_factor?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorWebauthnAuthenticatorwebauthnstage {
    name?: string | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    friendly_name?: string | KeyKeyof;
    user_verification?: ("required" | "preferred" | "discouraged") | KeyKeyof;
    authenticator_attachment?: (null | "platform" | "cross-platform") | KeyKeyof;
    resident_key_requirement?: ("discouraged" | "preferred" | "required") | KeyKeyof;
    hints?: (("security-key" | "client-device" | "hybrid") | KeyKeyof)[] | KeyKeyof;
    additional_accepted_origins?: (string | KeyKeyof)[] | KeyKeyof;
    device_type_restrictions?: (string | KeyKeyof)[] | KeyKeyof;
    max_attempts?: number | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesAuthenticatorWebauthnWebauthndevice {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesCaptchaCaptchastage {
    name?: string | KeyKeyof;
    public_key?: string | KeyKeyof;
    private_key?: string | KeyKeyof;
    js_url?: string | KeyKeyof;
    api_url?: string | KeyKeyof;
    request_content_type?: ("application/x-www-form-urlencoded" | "application/json") | KeyKeyof;
    interactive?: boolean | KeyKeyof;
    score_min_threshold?: number | KeyKeyof;
    score_max_threshold?: number | KeyKeyof;
    error_on_invalid_score?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesConsentConsentstage {
    name?: string | KeyKeyof;
    mode?: ("always_require" | "permanent" | "expiring") | KeyKeyof;
    consent_expire_in?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesDenyDenystage {
    name?: string | KeyKeyof;
    deny_message?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesDummyDummystage {
    name?: string | KeyKeyof;
    throw_error?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesEmailEmailstage {
    name?: string | KeyKeyof;
    use_global_settings?: boolean | KeyKeyof;
    host?: string | KeyKeyof;
    port?: number | KeyKeyof;
    username?: string | KeyKeyof;
    password?: string | KeyKeyof;
    use_tls?: boolean | KeyKeyof;
    use_ssl?: boolean | KeyKeyof;
    timeout?: number | KeyKeyof;
    from_address?: string | KeyKeyof;
    token_expiry?: string | KeyKeyof;
    subject?: string | KeyKeyof;
    template?: string | KeyKeyof;
    activate_user_on_success?: boolean | KeyKeyof;
    recovery_max_attempts?: number | KeyKeyof;
    recovery_cache_timeout?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesIdentificationIdentificationstage {
    name?: string | KeyKeyof;
    user_fields?: (("email" | "username" | "upn") | KeyKeyof)[] | KeyKeyof;
    password_stage?: (string | null) | KeyKeyof;
    captcha_stage?: (string | null) | KeyKeyof;
    case_insensitive_matching?: boolean | KeyKeyof;
    show_matched_user?: boolean | KeyKeyof;
    enrollment_flow?: (string | null) | KeyKeyof;
    recovery_flow?: (string | null) | KeyKeyof;
    passwordless_flow?: (string | null) | KeyKeyof;
    sources?: (string | KeyKeyof)[] | KeyKeyof;
    show_source_labels?: boolean | KeyKeyof;
    pretend_user_exists?: boolean | KeyKeyof;
    enable_remember_me?: boolean | KeyKeyof;
    webauthn_stage?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesInvitationInvitation {
    name?: string | KeyKeyof;
    expires?: (string | null) | KeyKeyof;
    fixed_data?:
        | {
              [k: string]: unknown;
          }
        | KeyKeyof;
    created_by?: (number | null) | KeyKeyof;
    single_use?: boolean | KeyKeyof;
    flow?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesInvitationInvitationstage {
    name?: string | KeyKeyof;
    continue_flow_without_invitation?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesPasswordPasswordstage {
    name?: string | KeyKeyof;
    backends?:
        | (
              | (
                    | "authentik.core.auth.InbuiltBackend"
                    | "authentik.core.auth.TokenBackend"
                    | "authentik.sources.ldap.auth.LDAPBackend"
                    | "authentik.sources.kerberos.auth.KerberosBackend"
                )
              | KeyKeyof
          )[]
        | KeyKeyof;
    configure_flow?: (string | null) | KeyKeyof;
    failed_attempts_before_cancel?: number | KeyKeyof;
    failed_attempts_before_lockout?: number | KeyKeyof;
    last_attempt_warning_message?: string | KeyKeyof;
    lockout_message?: string | KeyKeyof;
    allow_show_password?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesPromptPrompt {
    name?: string | KeyKeyof;
    field_key?: string | KeyKeyof;
    label?: string | KeyKeyof;
    type?:
        | (
              | "text"
              | "text_area"
              | "text_read_only"
              | "text_area_read_only"
              | "username"
              | "email"
              | "password"
              | "password_viewable"
              | "number"
              | "checkbox"
              | "radio-button-group"
              | "dropdown"
              | "date"
              | "date-time"
              | "file"
              | "separator"
              | "hidden"
              | "static"
              | "alert_info"
              | "alert_warning"
              | "alert_danger"
              | "ak-locale"
          )
        | KeyKeyof;
    required?: boolean | KeyKeyof;
    placeholder?: string | KeyKeyof;
    initial_value?: string | KeyKeyof;
    order?: number | KeyKeyof;
    sub_text?: string | KeyKeyof;
    placeholder_expression?: boolean | KeyKeyof;
    initial_value_expression?: boolean | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesPromptPromptstage {
    name?: string | KeyKeyof;
    fields?: (string | KeyKeyof)[] | KeyKeyof;
    validation_policies?: (string | KeyKeyof)[] | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesRedirectRedirectstage {
    name?: string | KeyKeyof;
    keep_context?: boolean | KeyKeyof;
    mode?: ("static" | "flow") | KeyKeyof;
    target_static?: string | KeyKeyof;
    target_flow?: (string | null) | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesUserDeleteUserdeletestage {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesUserLoginUserloginstage {
    name?: string | KeyKeyof;
    session_duration?: string | KeyKeyof;
    terminate_other_sessions?: boolean | KeyKeyof;
    remember_me_offset?: string | KeyKeyof;
    network_binding?:
        | ("no_binding" | "bind_asn" | "bind_asn_network" | "bind_asn_network_ip")
        | KeyKeyof;
    geoip_binding?:
        | (
              | "no_binding"
              | "bind_continent"
              | "bind_continent_country"
              | "bind_continent_country_city"
          )
        | KeyKeyof;
    remember_device?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesUserLogoutUserlogoutstage {
    name?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikStagesUserWriteUserwritestage {
    name?: string | KeyKeyof;
    user_creation_mode?: ("never_create" | "create_when_required" | "always_create") | KeyKeyof;
    create_users_as_inactive?: boolean | KeyKeyof;
    create_users_group?: (string | null) | KeyKeyof;
    user_type?:
        | ("internal" | "external" | "service_account" | "internal_service_account")
        | KeyKeyof;
    user_path_template?: string | KeyKeyof;
    [k: string]: unknown;
}
export interface ModelAuthentikTasksSchedulesSchedule {
    rel_obj_id?: (string | null) | KeyKeyof;
    crontab?: string | KeyKeyof;
    paused?: boolean | KeyKeyof;
    [k: string]: unknown;
}
