# Dynamic Client Registration: conformance fixes

Branch `providers/oauth2-dcr-conformance`. Everything here was found by running the
OpenID Foundation conformance suite against authentik's DCR endpoint with
`client_registration=dynamic_client` (the local harness in `tests/openid_conformance/`,
new test `test_oidc_dcr.py`), and by integrating a Dell OpenManage Enterprise 3.10
appliance, which registers itself through DCR. Each change below links to the clause
that requires it and to the test or device that failed without it.

Before the fixes, every module of `oidcc-basic-certification-test-plan` in
`dynamic_client` mode failed on the same two conditions. With changes 1 to 3 the full plan
reported 26 passed, 5 review, 2 skipped, 4 warnings and 1 failed; change 4 turns that last
failure into a skip (see `tests/openid_conformance/exports/`).

## 1. Registered clients use the parent provider's issuer and keys

**Change:** `OAuth2Provider.dcr_parent` (self-referencing FK, set on every provider created
through DCR). `get_issuer()`, `jwt_key`, `encode()`, `encrypt()`, the JWKS view, the
discovery document and `end_session` all resolve through `issuer_provider`, which is the
parent when `dcr_parent` is set. Migration `0039`.

**Why:** a client that registers through the parent's `registration_endpoint` discovered the
parent's `issuer` and `jwks_uri`. It validates every ID token against them. The child
provider used to sign tokens with its own slug-based issuer and its own (usually absent,
so HS256) key.

- OpenID Connect Core 1.0 §3.1.3.7, ID Token validation step 2: the `iss` claim "MUST exactly
  match the value of the `iss` (issuer) Claim" the client obtained from Discovery.
  <https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation>
- OpenID Connect Discovery 1.0 §3: `jwks_uri` is the document holding the OP's signing keys.
  <https://openid.net/specs/openid-connect-discovery-1_0.html#ProviderMetadata>
- Conformance failure before the fix: `ValidateIdToken` "Issuer mismatch" (expected
  `https://host/`, actual `https://host/application/o/authentik-dcr-<id>/`) and
  `ValidateIdTokenSignature` "server JWKS does not contain a key with the correct kty"
  (`alg = HS256`, `kid = null`). Both failed in every module of the plan.
- Dell OME: the same two problems had to be worked around by hand-editing the child
  provider's signing key and swapping application slugs.

## 2. RFC 7592 client configuration endpoint

**Change:** registration responses include `registration_access_token` and
`registration_client_uri`. New endpoint
`/application/o/<parent_slug>/register/<client_id>/` (view
`DynamicClientConfigurationView`) supports `GET` (read), `PUT` (replace metadata) and
`DELETE` (deprovision), authenticated with the registration access token. New fields
`OAuth2Provider.registration_access_token` and `registration_metadata`.

**Why:**

- OpenID Connect Dynamic Client Registration 1.0 §3.2: "Implementations MUST either return
  both a Client Configuration Endpoint and a Registration Access Token or neither."
  <https://openid.net/specs/openid-connect-registration-1_0.html#RegistrationResponse>
- RFC 7592 §2.1, §2.2, §2.3 (read, update, delete; 401 for unknown client or bad token;
  204 on delete). <https://www.rfc-editor.org/rfc/rfc7592#section-2>
- Conformance: `UnregisterDynamicallyRegisteredClient` is run after every module and
  warned "Error when calling registration_client_uri" (HTTP 404) when the fields were
  stubbed, and could not clean up at all without them; `VerifyClientManagementCredentials`
  checks the both-or-neither rule.
- Dell OME: marks registration FAILED unless both fields are present, and uses them to
  re-register after an upgrade or certificate change and to delete the client.
  Keycloak, PingFederate, Okta and Auth0 all return them, which is why clients assume them.

## 3. Registration response returns all registered metadata

**Change:** the response (and the read endpoint) returns everything stored for the client:
`redirect_uris`, `grant_types`, `response_types`, `token_endpoint_auth_method`, `scope`,
`subject_type`, `client_id_issued_at`, and the stored client metadata (`client_name`,
`client_uri`, `logo_uri`, `contacts`, `tos_uri`, `policy_uri`, `software_id`,
`software_version`, `application_type`). Unknown metadata is ignored.

**Why:**

- RFC 7591 §3.2.1: "the authorization server MUST return all registered metadata about this
  client, including any fields provisioned by the authorization server itself."
  <https://www.rfc-editor.org/rfc/rfc7591#section-3.2.1>
- RFC 7591 §2: "The authorization server MUST ignore any client metadata sent by the
  client that it does not understand."
- RFC 7592 §2.2: an update "MUST include all client metadata fields as returned to the
  client", which is only possible if the server returns them.

## 4. `request_uri` is rejected as unsupported

**Change:** the authorization endpoint answers a `request_uri` parameter with
`error=request_uri_not_supported` (it already did so for `request`), and the discovery
document advertises `request_uri_parameter_supported: false`.

**Why:** authentik does not fetch request objects by reference, but silently ignored the
parameter and continued without the `state` and `nonce` carried inside the object. The
Discovery default for the flag is `true`, so authentik also claimed support it did not have.

- OpenID Connect Core 1.0 §6.2 and §3.1.2.6: `request_uri_not_supported`.
  <https://openid.net/specs/openid-connect-core-1_0.html#AuthError>
- OpenID Connect Discovery 1.0 §3: "request_uri_parameter_supported ... If omitted, the
  default value is true."
- Conformance failure: `oidcc-request-uri-unsigned-supported-correctly-or-rejected-as-unsupported`
  ("State was passed in request, but is missing from response", "Nonce values mismatch").
  This module only exists in dynamic-client plans because it registers `request_uris`.

## 5. Duplicate `client_name` no longer returns 500

**Change:** provider names derived from `client_name` get a numeric suffix when taken, the
same way application slugs already did.

**Why:** `Provider.name` is unique, `client_name` is not. Two clients registering with the
same name (the conformance suite does this constantly, and a fleet of identical devices
would too) hit an `IntegrityError`. Found by the new `test_client_configuration_requires_token`.

## Not in this branch

Found during the same work but deliberately left out, either because they are not spec
matters or because they are larger features:

- Dell OME requires a Keycloak-shaped Initial Access Token (`typ: "InitialAccessToken"`,
  `iss`/`aud` = issuer). The specs leave the token format opaque (OIDC Registration §3), so
  this is vendor compatibility, not conformance. Needs a "registration token" feature.
- Dell OME strips the trailing slash of the Discovery URI at registration but not at login,
  requesting `<issuer>//.well-known/openid-configuration`. That is an OME bug (Discovery 1.0
  §4 requires the client to strip it); authentik could tolerate it cheaply.
- Dell OME sends `redirect_uris` ending in `*`, a Keycloak wildcard convention, not a spec one.
- The Dynamic OP certification profile (`oidcc-dynamic-certification-test-plan`, 23 modules)
  authenticates every client with `private_key_jwt` using the `jwks` sent at registration,
  and uses `request_uri` and pairwise `sector_identifier_uri`. authentik can only verify
  client JWTs against federated OAuth sources, so that profile needs per-client key storage.
- The parent-child inheritance is only exposed on the model; the admin API and UI do not
  yet show which provider a client was registered through.

## Running the conformance plan locally

```bash
docker compose -f tests/openid_conformance/compose.yml up -d --wait
COMPOSE_PROFILES=selenium docker compose -f tests/e2e/compose.yml up -d chromium
psql -h localhost -U postgres -c 'DROP DATABASE IF EXISTS test_authentik'   # if migrations changed
LOCAL_IP=host.docker.internal make test tests/openid_conformance/test_oidc_dcr.py
```

`LOCAL_IP=host.docker.internal` is needed on macOS; the harness otherwise resolves the host
to 0.0.0.0, and the LAN IP times out from inside Docker Desktop. Results land in
`tests/openid_conformance/exports/dcr-results-<plan>.txt`.
