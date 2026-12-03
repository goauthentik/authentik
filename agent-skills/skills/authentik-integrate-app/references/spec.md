# Integration spec format

The spec is YAML. `ak-agent integration plan` validates it and prints every
problem it finds. Omitted optional fields take the defaults shown.

```yaml
version: 1
app:
    name: Acme Wiki # display name; also used to name the provider
    slug: acme-wiki # lowercase letters, digits, - and _
    launch_url: https://wiki.example.com/ # optional; where the app dashboard tile points
    group: Knowledge # optional dashboard group
    description: Team wiki # optional

protocol: saml # saml | oidc

saml: # only when protocol is saml
    acs_url: https://wiki.example.com/saml/acs # required
    audience: https://wiki.example.com/saml/metadata # SP entity ID; most apps require it
    sp_binding: post # post (default) | redirect: how authentik sends the response
    sign_assertion: true # default true
    sign_response: false # default false; set true if the app requires a signed response
    name_id: email # persistent (default, hashed user ID) | email | username | uid | upn
    attributes: # optional; one property mapping is created per attribute
        - name: email # the exact attribute name the app expects
          value: email # email | username | name | first_name | last_name | uid | upn | groups | expression
        - name: displayName
          value: name
        - name: role
          value: expression
          expression: | # Python, only when value is expression
              return "admin" if request.user.is_superuser else "member"
    sls_url: https://wiki.example.com/saml/sls # optional single logout URL
    default_relay_state: "" # optional; for IdP-initiated login
    issuer_override: "" # optional; only if the app insists on a specific IdP entity ID

oidc: # only when protocol is oidc
    client_type: confidential # confidential (default; server-side apps) | public (SPAs, mobile, CLIs)
    grant_types: [authorization_code, refresh_token] # default; add others only if the app's docs require them
    redirect_uris:
        - url: https://wiki.example.com/oauth/callback
          matching_mode: strict # strict (default) | regex
    scopes: [openid, email, profile] # built in: openid, email, profile, offline_access, entitlements
    custom_scopes: # optional; for claims the built-in scopes don't provide
        - name: groups
          description: Group membership
          expression: |
              return {"groups": [group.name for group in request.user.all_groups()]}
    sub_mode: hashed_user_id # hashed_user_id (default) | user_id | user_uuid | user_username | user_email | user_upn
    include_claims_in_id_token: true # default true
    logout_uri: https://wiki.example.com/oauth/backchannel-logout # optional back-channel logout
    signing: rs256 # rs256 (default, signed with the authentik certificate) | hs256

scim: # optional user provisioning
    url: https://wiki.example.com/scim/v2/
    token_file: ./acme-wiki-scim-token.txt # path to a file the user created; never the token
    compatibility_mode: default # default | aws | slack | sfdc | gitlab | webex | vcenter

authentik: # optional overrides; defaults are the authentik built-ins
    authorization_flow: default-provider-authorization-implicit-consent
    invalidation_flow: default-provider-invalidation-flow
    signing_certificate: authentik Self-signed Certificate

sources: # where each researched value came from
    saml.acs_url:
        source: https://docs.example.com/sso/saml
        confidence: high # high | medium | low
    saml.attributes:
        source: https://docs.example.com/sso/saml#attributes
        confidence: medium
        note: docs show "email" in a screenshot only
```

## Choosing values

- **Slug** becomes part of authentik's URLs (`/application/saml/<slug>/...`,
  `/application/o/<slug>/...`). Use the app's name in lowercase with hyphens.
- **`groups` attribute or claim**: only add it if the app maps groups to roles.
- **`sub_mode`**: keep `hashed_user_id` unless the app matches existing accounts
  by email or username; then use `user_email` or `user_username`.
- **`name_id`**: use exactly the NameID format the vendor's docs require
  (`...:nameid-format:emailAddress` → `email`, `...:nameid-format:persistent` →
  `persistent`). Check the docs for this explicitly; many apps reject the wrong
  format. Only when the docs say nothing, keep the default `persistent`.
- **Signing**: when the docs ask for both a signed response and a signed
  assertion, set both to true. When they don't say, keep the defaults.
