# Troubleshooting a failed sign-in

Ask the user for the exact error the application shows, then check in this
order. Recent authentik events often name the problem:
`ak-agent api GET "events/events/?ordering=-created&page_size=20"`.

| Symptom                                           | Likely cause                                                            | Fix                                                                                  |
| ------------------------------------------------- | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| SAML: "invalid audience" or "entity ID mismatch"  | `audience` differs from the app's SP entity ID                          | Correct the spec, remove and re-apply, or edit the provider with the user's approval |
| SAML: "invalid signature" / "response not signed" | App checks the response signature                                       | Set `sign_response: true`                                                            |
| SAML: user not found / wrong account              | NameID or email attribute doesn't match how the app identifies users    | Change `name_id` or the attribute name to match the docs                             |
| SAML: "invalid issuer"                            | App was given the wrong IdP entity ID                                   | Give the IdP entity ID from `integration details`                                    |
| OIDC: "redirect_uri mismatch"                     | Redirect URI differs by scheme, port, path or trailing slash            | Use the exact URI from the app's error message                                       |
| OIDC: "issuer mismatch"                           | Issuer with or without trailing slash, or discovery URL given as issuer | Give the issuer exactly as `integration details` prints it                           |
| OIDC: "invalid_client"                            | Wrong client ID or secret, or public/confidential mismatch              | Re-check the values; regenerate the secret file                                      |
| Access denied in authentik                        | A policy binding or group restriction blocks the user                   | `ak-agent integration verify <slug> --user <username>`                               |

Fixing a provider setting changes an existing object: show the user the exact
change and get approval before making it.
