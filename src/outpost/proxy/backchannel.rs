//! Backchannel (server-to-server) OAuth calls.

use eyre::Result;
use jsonwebtoken::jwk::JwkSet;
use reqwest::header::{HOST, HeaderName};
use reqwest_middleware::{ClientWithMiddleware, RequestBuilder};
use serde::Deserialize;
use tracing::warn;
use url::Url;

use crate::outpost::proxy::claims::Claims;

const X_FORWARDED_PROTO: HeaderName = HeaderName::from_static("x-forwarded-proto");

/// OAuth transport that preserves browser-facing `Host` overrides.
///
/// HTTP/2 derives `:authority` from the internal URL, conflicting with the
/// overridden `Host` (RFC 9113 §8.3.1). Require HTTP/1.1 for this connection pool
/// and keep it separate from the authenticated API client.
#[derive(Debug, Clone)]
pub(crate) struct BackchannelClient {
    inner: ClientWithMiddleware,
}

impl BackchannelClient {
    pub(crate) fn new(builder: reqwest::ClientBuilder) -> Result<Self> {
        let client = builder.http1_only().build()?;
        Ok(Self {
            inner: reqwest_middleware::ClientBuilder::new(client).build(),
        })
    }
}

/// `host[:port]` for `url`, leaving out the scheme's default port.
fn authority(url: &Url) -> Option<String> {
    let host = url.host_str()?;
    Some(match url.port() {
        Some(port) => format!("{host}:{port}"),
        None => host.to_owned(),
    })
}

/// The host and scheme to claim on backchannel requests.
///
/// The core derives a provider's issuer from the request host and forwarded
/// scheme, so a request sent to the internal host has to present the
/// browser-facing one for the resulting token to verify against
/// [`OidcEndpoint::issuer`](crate::outpost::proxy::endpoint::OidcEndpoint).
#[derive(Debug, Clone)]
pub(crate) struct TokenHost {
    host: String,
    scheme: String,
}

impl TokenHost {
    /// Build the override from a browser-facing URL, or `None` if it has no host.
    pub(crate) fn new(url: &Url) -> Option<Self> {
        Some(Self {
            host: authority(url)?,
            scheme: url.scheme().to_owned(),
        })
    }

    /// Claim the host and scheme on a request bound for `target`.
    ///
    /// Omit an unnecessary override when the target authority already matches.
    /// HTTP/2 permits `Host` alongside `:authority`, but forbids conflicting
    /// values. The backchannel client uses HTTP/1.1 so an override is effective.
    fn apply(&self, request: RequestBuilder, target: &str) -> RequestBuilder {
        if self.addresses(target) {
            return request;
        }
        request
            .header(HOST, self.host.as_str())
            .header(X_FORWARDED_PROTO, self.scheme.as_str())
    }

    /// Whether `target` already points at the host this override would claim.
    fn addresses(&self, target: &str) -> bool {
        Url::parse(target)
            .ok()
            .as_ref()
            .and_then(authority)
            .is_some_and(|authority| authority == self.host)
    }
}

#[derive(Deserialize)]
struct TokenResponse {
    #[serde(default)]
    access_token: String,
    #[serde(default)]
    id_token: String,
}

#[derive(Deserialize)]
struct IntrospectionResponse {
    #[serde(flatten)]
    claims: Claims,
    #[serde(default)]
    active: bool,
    /// Confirmation claim of a sender-constrained token (RFC 7800, RFC 8705 §3.2).
    #[serde(default)]
    cnf: Option<serde_json::Value>,
}

impl IntrospectionResponse {
    /// Claims of a token the outpost can accept as a bearer token.
    ///
    /// A token with a confirmation claim is only valid together with proof of the
    /// key or client certificate it names. The outpost never checks that proof,
    /// so it rejects such tokens instead of treating them as bearer tokens.
    fn into_bearer_claims(self) -> Option<Claims> {
        if !self.active {
            return None;
        }
        if self.cnf.is_some() {
            warn!("rejecting a sender-constrained token the outpost can't verify");
            return None;
        }
        Some(self.claims)
    }
}

/// Exchange an authorization code for an access token (used as the ID token).
///
/// `token_host`, when set and different from `token_url`, makes the request
/// claim the browser-facing host and scheme so the issuer matches even though
/// the request goes over the backchannel.
pub(crate) async fn exchange_code(
    client: &BackchannelClient,
    token_url: &str,
    token_host: Option<&TokenHost>,
    code: &str,
    redirect_uri: &str,
    client_id: &str,
    client_secret: &str,
) -> Result<String> {
    let mut request = client.inner.post(token_url).form(&[
        ("grant_type", "authorization_code"),
        ("code", code),
        ("redirect_uri", redirect_uri),
        ("client_id", client_id),
        ("client_secret", client_secret),
    ]);
    if let Some(host) = token_host {
        request = host.apply(request, token_url);
    }
    let response = request.send().await?.error_for_status()?;
    Ok(response.json::<TokenResponse>().await?.access_token)
}

/// Fetch and parse the provider JWKS.
pub(crate) async fn fetch_jwks(client: &BackchannelClient, jwks_uri: &str) -> Result<JwkSet> {
    let response = client
        .inner
        .get(jwks_uri)
        .send()
        .await?
        .error_for_status()?;
    Ok(response.json::<JwkSet>().await?)
}

/// Request a token via the `client_credentials` grant, returning the id token.
pub(crate) async fn client_credentials_token(
    client: &BackchannelClient,
    token_url: &str,
    token_host: Option<&TokenHost>,
    client_id: &str,
    username: &str,
    password: &str,
    scope: &str,
) -> Result<Option<String>> {
    let mut request = client.inner.post(token_url).form(&[
        ("grant_type", "client_credentials"),
        ("client_id", client_id),
        ("username", username),
        ("password", password),
        ("scope", scope),
    ]);
    if let Some(host) = token_host {
        request = host.apply(request, token_url);
    }
    let response = request.send().await?;
    if !response.status().is_success() {
        return Ok(None);
    }
    Ok(Some(response.json::<TokenResponse>().await?.id_token))
}

/// Introspect a bearer token, returning its claims when the token is active.
pub(crate) async fn introspect_token(
    client: &BackchannelClient,
    introspection_url: &str,
    token_host: Option<&TokenHost>,
    client_id: &str,
    client_secret: &str,
    token: &str,
) -> Result<Option<Claims>> {
    let mut request = client.inner.post(introspection_url).form(&[
        ("client_id", client_id),
        ("client_secret", client_secret),
        ("token", token),
    ]);
    if let Some(host) = token_host {
        request = host.apply(request, introspection_url);
    }
    let response = request.send().await?;
    if !response.status().is_success() {
        return Ok(None);
    }
    let Some(mut claims) = response
        .json::<IntrospectionResponse>()
        .await?
        .into_bearer_claims()
    else {
        return Ok(None);
    };
    token.clone_into(&mut claims.raw_token);
    Ok(Some(claims))
}

#[cfg(test)]
mod tests {
    use reqwest::header::HOST;
    use reqwest_middleware::{ClientBuilder, ClientWithMiddleware};
    use url::Url;

    use super::{IntrospectionResponse, TokenHost, X_FORWARDED_PROTO};

    fn client() -> ClientWithMiddleware {
        ClientBuilder::new(reqwest::Client::new()).build()
    }

    fn introspected(body: serde_json::Value) -> Option<String> {
        serde_json::from_value::<IntrospectionResponse>(body)
            .expect("valid introspection response")
            .into_bearer_claims()
            .map(|claims| claims.sub)
    }

    #[test]
    fn accepts_active_bearer_tokens() {
        assert_eq!(
            introspected(serde_json::json!({"active": true, "sub": "user"})),
            Some("user".to_owned()),
        );
        assert_eq!(
            introspected(serde_json::json!({"active": false, "sub": "user"})),
            None
        );
    }

    #[test]
    fn rejects_sender_constrained_tokens() {
        for cnf in [
            serde_json::json!({"x5t#S256": "A4DtL2JmUMhAsvJj5tKyn64SqzmuXbMrJa0n761y5v0"}),
            serde_json::json!({"jkt": "0ZcOCORZNYy-DWpqq30jZyJGHTN0d2HglBV3uiguA4I"}),
        ] {
            assert_eq!(
                introspected(serde_json::json!({"active": true, "sub": "user", "cnf": cnf})),
                None,
            );
        }
    }

    fn token_host(raw: &str) -> TokenHost {
        TokenHost::new(&Url::parse(raw).expect("valid url")).expect("url has a host")
    }

    #[test]
    fn overrides_host_and_forwarded_scheme() {
        // A request to the internal token endpoint must claim the browser-facing host and scheme,
        // otherwise the core mints a token whose issuer is `http://...` and verification against
        // the `https://` issuer fails.
        const TARGET: &str = "http://localhost:8000/application/o/token/";

        let request = token_host("https://authentik.test.goauthentik.io/")
            .apply(client().post(TARGET), TARGET)
            .build()
            .expect("failed to build request");

        assert_eq!(
            request.headers().get(HOST).expect("host header"),
            "authentik.test.goauthentik.io"
        );
        assert_eq!(
            request
                .headers()
                .get(X_FORWARDED_PROTO)
                .expect("forwarded proto header"),
            "https"
        );
    }

    #[test]
    fn leaves_request_alone_when_target_matches() {
        // The transport already derives the desired authority from the URL.
        for target in [
            "https://authentik.test.goauthentik.io/application/o/token/",
            "https://authentik.test.goauthentik.io:443/application/o/token/",
        ] {
            let request = token_host("https://authentik.test.goauthentik.io/")
                .apply(client().post(target), target)
                .build()
                .expect("failed to build request");

            assert!(request.headers().get(HOST).is_none(), "target: {target}");
            assert!(
                request.headers().get(X_FORWARDED_PROTO).is_none(),
                "target: {target}"
            );
        }
    }

    #[test]
    fn overrides_when_only_the_port_differs() {
        const TARGET: &str = "https://authentik.test.goauthentik.io:9443/application/o/token/";

        let request = token_host("https://authentik.test.goauthentik.io/")
            .apply(client().post(TARGET), TARGET)
            .build()
            .expect("failed to build request");

        assert_eq!(
            request.headers().get(HOST).expect("host header"),
            "authentik.test.goauthentik.io"
        );
    }

    #[test]
    fn keeps_non_default_port() {
        let host = token_host("http://authentik.test.goauthentik.io:9000/");
        assert_eq!(host.host, "authentik.test.goauthentik.io:9000");
        assert_eq!(host.scheme, "http");

        assert_eq!(
            token_host("https://authentik.test.goauthentik.io:443/").host,
            "authentik.test.goauthentik.io"
        );
    }

    #[test]
    fn rejects_url_without_host() {
        assert!(TokenHost::new(&Url::parse("file:///tmp/authentik").expect("valid url")).is_none());
    }
}

#[cfg(test)]
mod transport_tests;
