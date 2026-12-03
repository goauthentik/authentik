# SAML: reading vendor docs

authentik is the identity provider (IdP); the application is the service
provider (SP). Vendors use many names for the same thing.

## Values you put in the spec (from the vendor)

| Spec field        | Vendor may call it                                                                                                                                  |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `saml.acs_url`    | Assertion Consumer Service URL, ACS URL, Reply URL, Single sign-on URL (on the SP side), Callback URL, SAML endpoint                                |
| `saml.audience`   | SP Entity ID, Audience URI, Identifier, Service Provider Issuer, Relying party identifier                                                           |
| `saml.sls_url`    | Single Logout URL, SLO URL, Logout URL (SP side)                                                                                                    |
| `saml.sp_binding` | Binding for the response; almost always HTTP-POST                                                                                                   |
| `saml.name_id`    | NameID format: emailAddress → `email`; persistent → `persistent`; unspecified → usually `email` or `username` (check what value the app matches on) |
| `saml.attributes` | Attribute statements, claims, user attributes, attribute mapping                                                                                    |

If the vendor publishes SP metadata XML, the ACS URL is the `Location` of
`AssertionConsumerService` and the audience is the `entityID` of
`EntityDescriptor`.

## Values the user puts in the app (from `ak-agent integration details`)

| Vendor field                                               | authentik value                                                                       |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| IdP SSO URL, Sign-in URL, SAML 2.0 Endpoint, Login URL     | SSO URL (any binding); the Redirect or POST one only if the app asks for that binding |
| IdP Entity ID, Issuer, Identity Provider Issuer            | IdP entity ID / issuer                                                                |
| IdP metadata URL                                           | Metadata URL (offer this first when the app accepts metadata)                         |
| X.509 certificate, Signing certificate, Public certificate | the PEM from `--cert-file`                                                            |
| IdP SLO URL, Logout URL                                    | SLO URL                                                                               |

## Pitfalls

- Attribute names are case-sensitive and must match the docs exactly,
  including prefixes such as `User.Email` or full URIs such as
  `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress`.
- Apps that check both signatures fail with only the assertion signed: set
  `sign_response: true` when the docs mention a signed response or "sign both".
- Tenant-specific URLs (with the customer's subdomain or org ID) come from the
  user; never guess the subdomain.
- authentik 2026.5 and later use `https://<authentik>/application/saml/<slug>/metadata/`
  as the IdP entity ID. Older guides that say "issuer: authentik" are out of date.
