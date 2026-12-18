use std::sync::Arc;

use ak_axum::{error::Result, extract::host::Host};
use axum::{
    extract::{Request, State},
    http::{HeaderMap, Method, StatusCode, header::CONTENT_TYPE},
    response::{IntoResponse as _, Response},
};
use metrics::histogram;
use serde_json::json;
use tokio::time::Instant;
use tracing::{debug, instrument, trace, warn};

use crate::outpost::proxy::{ProxyOutpost, application};

#[instrument(skip_all)]
pub(crate) async fn handle_ping(
    method: Method,
    Host(host): Host,
    State(outpost): State<Arc<ProxyOutpost>>,
) -> Response {
    let start = Instant::now();
    histogram!(
        "authentik_outpost_proxy_request_duration_seconds",
        "outpost_name" => outpost.controller.outpost.load().name.clone(),
        "method" => method.to_string(),
        "host" => host,
        "type" => "ping",
    )
    .record(start.elapsed().as_secs_f64());
    StatusCode::NO_CONTENT.into_response()
}

/// The response to a request whose host matches no proxy provider on this
/// outpost, so a misconfigured provider or reverse proxy shows up in the logs
/// and in the response instead of as a bare 404.
pub(super) fn no_app_for_host(host: &str, headers: &HeaderMap) -> Response {
    trace!(?headers, "tracing headers for no hostname match");
    warn!(host, "no app for hostname");
    Response::builder()
        .status(StatusCode::BAD_REQUEST)
        .header(CONTENT_TYPE, "application/json")
        .body(
            json!({
                "message": "no app for hostname",
                "host": host,
                "detail": format!("check the outpost settings and make sure '{host}' is included."),
            })
            .to_string()
            .into(),
        )
        .expect("infallible")
}

#[instrument(skip_all)]
pub(super) async fn default(
    method: Method,
    Host(host): Host,
    State(outpost): State<Arc<ProxyOutpost>>,
    request: Request,
) -> Result<Response> {
    let start = Instant::now();

    let app = outpost.lookup_app(&host).or_else(|| {
        // If we only have a single app, host name switching doesn't matter.
        let apps = outpost.apps.load();
        if apps.len() == 1
            && let Some(app) = apps.values().next()
        {
            debug!(app = app.provider.name, "found a single app, using it");
            return Some(Arc::clone(app));
        }
        None
    });
    let Some(app) = app else {
        return Ok(no_app_for_host(&host, request.headers()));
    };

    trace!("passing to application");
    let response = application::handlers::handle(app, request).await?;

    histogram!(
        "authentik_outpost_proxy_request_duration_seconds",
        "outpost_name" => outpost.controller.outpost.load().name.clone(),
        "method" => method.to_string(),
        "host" => host,
        "type" => "app",
    )
    .record(start.elapsed().as_secs_f64());

    Ok(response)
}
