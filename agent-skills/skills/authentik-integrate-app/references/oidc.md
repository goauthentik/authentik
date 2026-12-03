# OIDC / OAuth2: reading vendor docs

authentik is the OpenID provider; the application is the client (relying party).

## Values you put in the spec (from the vendor)

| Spec field           | Vendor may call it                                                                                                             |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `oidc.redirect_uris` | Redirect URI, Callback URL, Reply URL, Authorized redirect URI, Sign-in redirect URI                                           |
| `oidc.client_type`   | Confidential if the app has a server that keeps a client secret; public for browser-only apps, mobile apps and CLIs using PKCE |
| `oidc.scopes`        | Scopes, Requested scopes (often `openid email profile`)                                                                        |
| `oidc.logout_uri`    | Back-channel logout URI (only if the app supports OIDC back-channel logout)                                                    |
| `oidc.custom_scopes` | Needed when the app reads a claim the built-in scopes don't provide, typically `groups` or a role claim                        |

Built-in scopes: `openid` (subject), `email` (`email`, `email_verified`),
`profile` (`name`, `given_name`, `preferred_username`, `nickname`, `groups`),
`offline_access` (refresh tokens), `entitlements`.

## Values the user puts in the app (from `ak-agent integration details`)

| Vendor field                                       | authentik value               |
| -------------------------------------------------- | ----------------------------- |
| Issuer, Issuer URL, Authority, OpenID provider URL | Issuer                        |
| Discovery URL, Well-known URL, Metadata URL        | Discovery URL                 |
| Authorization endpoint, Auth URL                   | Authorize URL                 |
| Token endpoint                                     | Token URL                     |
| Userinfo endpoint, API URL                         | Userinfo URL                  |
| JWKS URI, Certificate URL                          | JWKS URL                      |
| Client ID, Application ID                          | Client ID                     |
| Client secret                                      | the file from `--secret-file` |

## Pitfalls

- Redirect URIs match exactly, including scheme, port, path and trailing
  slash. Use `matching_mode: regex` only when the app generates URIs (for
  example one per tenant), and anchor the pattern with `^` and `$`.
- Issuer mismatches are the most common failure: the issuer ends with a slash
  (`.../application/o/<slug>/`). Some apps want the issuer, others the
  discovery URL; give the one the docs name.
- Apps that match users by email need the `email` scope, and may need
  `sub_mode: user_email`.
- A public client has no secret; don't create a confidential client for a SPA.
