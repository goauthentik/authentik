use std::{collections::HashMap, sync::Arc};

use ak_axum::router::wrap_router;
use ak_client::{apis::outposts_api::outposts_proxy_list, models::ProxyMode};
use ak_common::{
    Tasks,
    api::{ServerConfig as ApiServerConfig, fetch_all},
    config,
    tls::{self, store::CertificateStore},
};
use arc_swap::ArcSwap;
use argh::FromArgs;
use axum::{Extension, Router, extract::Request, http::Uri, response::Response};
use axum_server::tls_rustls::RustlsConfig;
use eyre::Result;
use rustls::{
    ServerConfig,
    server::{ClientHello, ResolvesServerCert},
    sign::CertifiedKey,
};
use tracing::{debug, error, info, instrument, warn};

use self::backchannel::BackchannelClient;
use crate::outpost::{Outpost, OutpostController, proxy::application::Application};

mod allowlist;
pub(crate) mod application;
mod auth;
mod backchannel;
mod claims;
mod cookie;
mod endpoint;
mod error_page;
mod events;
pub(crate) mod handlers;
mod headers;
mod oauth;
mod oauth_state;
mod reverse_proxy;
mod session;
mod token;
mod upstream;

#[derive(Debug, Default, FromArgs, PartialEq, Eq)]
/// Run the authentik proxy outpost.
#[argh(subcommand, name = "proxy")]
#[expect(
    clippy::empty_structs_with_brackets,
    reason = "argh doesn't support unit structs"
)]
pub(crate) struct Cli {}

#[derive(Debug)]
pub(crate) struct ProxyOutpost {
    controller: Arc<OutpostController>,
    backchannel_client: BackchannelClient,
    apps: ArcSwap<HashMap<String, Arc<Application>>>,
    certificate_store: CertificateStore,
    default_cert: Arc<CertifiedKey>,
}

impl Outpost for ProxyOutpost {
    type Cli = Cli;

    const OUTPOST_TYPE: &'static str = "proxy";

    #[instrument(skip_all)]
    async fn new(controller: Arc<OutpostController>) -> Result<Self> {
        #[cfg(feature = "core")]
        let builder = if controller.is_embedded() {
            reqwest::ClientBuilder::new().unix_socket(crate::server::socket_path())
        } else {
            ApiServerConfig::new()?.client_builder()
        };
        #[cfg(not(feature = "core"))]
        let builder = ApiServerConfig::new()?.client_builder();

        Ok(Self {
            controller,
            backchannel_client: BackchannelClient::new(builder)?,
            apps: ArcSwap::from_pointee(HashMap::new()),
            certificate_store: CertificateStore::new(),
            default_cert: Arc::new(tls::self_signed::generate_certifiedkey()?),
        })
    }

    fn start(self: Arc<Self>, tasks: &mut Tasks) -> Result<()> {
        let router = build_router(Arc::clone(&self));

        // In non-embedded mode, we need to start http(s) listeners and filesystem cleanup.
        if !self.controller.is_embedded() {
            for addr in config::get().listen.http.iter().copied() {
                ak_axum::server::start_plain(tasks, "proxy-outpost", router.clone(), addr)?;
            }

            for addr in config::get().listen.https.iter().copied() {
                let resolver = Arc::clone(&self);
                let server_config = ServerConfig::builder_with_provider(tls::provider())
                    .with_safe_default_protocol_versions()?
                    .with_no_client_auth()
                    .with_cert_resolver(resolver);
                let rustls_config = RustlsConfig::from_config(Arc::new(server_config));
                ak_axum::server::start_tls(
                    tasks,
                    "proxy-outpost",
                    router.clone(),
                    addr,
                    rustls_config,
                )?;
            }

            let arbiter = tasks.arbiter();
            tasks
                .build_task()
                .name(&format!("{}::session_cleanup", module_path!()))
                .spawn(session::filesystem::cleanup_loop(arbiter))?;
        }

        Ok(())
    }

    #[instrument(skip_all)]
    async fn refresh(&self) -> Result<()> {
        debug!(
            outpost_pk = %self.controller.outpost.load().pk,
            "requesting providers for outpost"
        );

        let providers = fetch_all(
            |page| {
                outposts_proxy_list(
                    &self.controller.api_config,
                    None,
                    None,
                    Some(page),
                    Some(100_i32),
                    None,
                )
            },
            |r| &r.pagination,
            |r| r.results,
        )
        .await
        .inspect_err(|err| error!(?err, "failed to fetch providers"))?;
        debug!(count = providers.len(), "fetched providers");

        if providers.is_empty() && !self.controller.is_embedded() {
            warn!(
                "no providers assigned to this outpost, check outpost configuration in authentik"
            );
        }

        for (i, provider) in providers.iter().enumerate() {
            debug!(
                index = i,
                provider = provider.name,
                external_host = provider.external_host,
                assigned_to_app = provider.assigned_application_name,
                "provider details"
            );
        }

        let mut apps = HashMap::with_capacity(providers.len());

        for provider in providers {
            let provider_name = provider.name.clone();
            let Ok(application) = Application::new(self, provider)
                .await
                .inspect_err(|err| warn!(?err, "failed to setup application, skipping provider"))
            else {
                continue;
            };
            // Don't log this as `name`: the JSON log layer flattens the current span onto the top
            // level, and the span's own name is already emitted under `name`.
            info!(
                provider = provider_name,
                host = application.host,
                "loaded application"
            );

            apps.insert(application.host.clone(), Arc::new(application));
        }

        self.apps.store(Arc::new(apps));

        Ok(())
    }

    async fn end_session(&self, event: super::event::EventSessionEnd) -> Result<()> {
        let session_id = event.session_id;
        debug!(session_id, "ending sessions");
        let matches_session = move |claims: &claims::Claims| claims.sid == session_id;
        for app in self.apps.load_full().values() {
            if let Err(err) = app.session_store.logout(&matches_session).await {
                warn!(?err, provider = app.provider.name, "failed to end session");
            }
        }
        Ok(())
    }
}

impl ResolvesServerCert for ProxyOutpost {
    fn resolve(&self, client_hello: ClientHello<'_>) -> Option<Arc<CertifiedKey>> {
        Some(
            self.resolve_cert(&client_hello)
                .unwrap_or_else(|| Arc::clone(&self.default_cert)),
        )
    }

    fn only_raw_public_keys(&self) -> bool {
        false
    }
}

impl ProxyOutpost {
    pub(crate) fn resolve_cert(&self, client_hello: &ClientHello<'_>) -> Option<Arc<CertifiedKey>> {
        if let Some(server_name) = client_hello.server_name()
            && let Some(app) = self.apps.load().get(server_name)
            && let Some(cert) = &app.cert
        {
            return Some(Arc::clone(&cert.certified_key));
        }
        None
    }

    #[instrument(skip(self))]
    pub(crate) fn lookup_app(&self, host: &str) -> Option<Arc<Application>> {
        let apps = self.apps.load();

        if apps.is_empty() {
            return None;
        }

        if let Some(app) = apps.get(host) {
            debug!(app = app.provider.name, "found app based direct host match");
            return Some(Arc::clone(app));
        }

        // For forward_auth_domain, we don't have a direct app to domain relationship.
        // Check through all apps, and check how much of their cookie domain matches the host.
        // Return the application that has the longest match.
        let mut longest_match = None;
        let mut longest_len = 0_usize;

        for app in apps.values() {
            if app.provider.mode != Some(ProxyMode::ForwardDomain) {
                continue;
            }

            if let Some(cookie_domain) = app.provider.cookie_domain.as_deref() {
                // Check if the cookie domain has a leading period for a wildcard.
                // This will decrease the weight of a wildcard domain, but a request to example.com
                // with the cookie domain set to example.com will still be routed correctly.
                let domain = cookie_domain.trim_start_matches('.');

                if host.ends_with(domain) && domain.len() >= longest_len {
                    longest_len = domain.len();
                    longest_match = Some(Arc::clone(app));
                }
                // For forward_auth_domain, we need to response on the external domain too.
                if app.provider.external_host == host {
                    debug!(app = app.provider.name, "found app based on external_host");
                    return Some(Arc::clone(app));
                }
            }
        }

        if let Some(app) = &longest_match {
            debug!(app = app.provider.name, "found app based on cookie domain");
        }

        longest_match
    }

    /// The application that should serve this request from the embedded
    /// outpost, if any. `None` means the request belongs to the core backend.
    pub(crate) fn app_for_request(&self, host: &str, uri: &Uri) -> Option<Arc<Application>> {
        let app = self.lookup_app(host)?;
        app.should_handle_url(uri).then_some(app)
    }
}

async fn embedded_handle(
    Extension(app): Extension<Arc<Application>>,
    request: Request,
) -> ak_axum::error::Result<Response> {
    application::handlers::handle(app, request).await
}

pub(crate) fn embedded_router() -> Router {
    wrap_router(Router::new().fallback(embedded_handle), true)
}

fn build_router(outpost: Arc<ProxyOutpost>) -> Router {
    wrap_router(
        Router::new()
            .nest(
                "/outpost.goauthentik.io/ping",
                Router::new().fallback(handlers::handle_ping),
            )
            .fallback(handlers::default)
            .with_state(outpost),
        true,
    )
}

#[cfg(test)]
impl ProxyOutpost {
    /// An outpost serving one proxy-mode application on `host`, built without
    /// fetching its configuration from authentik.
    pub(crate) async fn with_app(host: &str) -> Self {
        let outpost = Self {
            controller: Arc::new(OutpostController {
                api_config: ak_client::apis::configuration::Configuration::default(),
                outpost: ArcSwap::from_pointee(ak_client::models::Outpost::default()),
                instance_uuid: uuid::Uuid::nil(),
                reload_offset: std::time::Duration::ZERO,
                m_info: metrics::Gauge::noop(),
                m_last_update: metrics::Gauge::noop(),
                m_connection: metrics::Gauge::noop(),
            }),
            backchannel_client: BackchannelClient::new(reqwest::Client::builder())
                .expect("backchannel client"),
            apps: ArcSwap::from_pointee(HashMap::new()),
            certificate_store: CertificateStore::new(),
            default_cert: Arc::new(
                tls::self_signed::generate_certifiedkey().expect("default certificate"),
            ),
        };
        let provider = ak_client::models::ProxyOutpostConfig {
            external_host: format!("http://{host}"),
            cookie_secret: Some("0123456789abcdef0123456789abcdef".to_owned()),
            mode: Some(ProxyMode::Proxy),
            ..Default::default()
        };
        let app = Application::new(&outpost, provider)
            .await
            .expect("application");
        outpost
            .apps
            .store(Arc::new(HashMap::from([(host.to_owned(), Arc::new(app))])));
        outpost
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use axum::{
        body::Body,
        http::{StatusCode, header},
    };
    use tower::ServiceExt as _;

    use super::{ProxyOutpost, build_router};

    #[tokio::test]
    async fn standalone_proxy_accepts_large_request_bodies() {
        const BODY_SIZE: usize = 32 * 1024 * 1024 + 1;
        const HOST: &str = "app.example.com";

        ak_common::config::init().expect("init config");
        let outpost = Arc::new(ProxyOutpost::with_app(HOST).await);
        let request = axum::extract::Request::builder()
            .method("POST")
            .header(header::HOST, HOST)
            .header(header::CONTENT_LENGTH, BODY_SIZE)
            .body(Body::from(vec![0_u8; BODY_SIZE]))
            .expect("build request");

        let response = build_router(outpost)
            .oneshot(request)
            .await
            .expect("infallible");
        // The request reaches the application and starts its login flow.
        assert_eq!(response.status(), StatusCode::FOUND);
    }

    #[tokio::test]
    async fn embedded_router_uses_the_application_for_each_request() {
        ak_common::config::init().expect("init config");
        let router = super::embedded_router();
        let send = |host: &'static str| {
            let router = router.clone();
            async move {
                let outpost = ProxyOutpost::with_app(host).await;
                let app = outpost.lookup_app(host).expect("configured application");
                let request = axum::extract::Request::builder()
                    .header(header::HOST, host)
                    .extension(app)
                    .body(Body::empty())
                    .expect("build request");
                let response = router.oneshot(request).await.expect("infallible");
                assert_eq!(response.status(), StatusCode::FOUND);
                let location = response.headers()[header::LOCATION]
                    .to_str()
                    .expect("location");
                assert!(
                    location.starts_with(&format!("http://{host}/outpost.goauthentik.io/start?"))
                );
            }
        };
        tokio::join!(send("one.example.com"), send("two.example.com"));
    }
}
