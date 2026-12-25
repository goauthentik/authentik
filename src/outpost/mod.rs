use std::{sync::Arc, time::Duration};

use ak_client::{
    apis::{configuration::Configuration, outposts_api::outposts_instances_list},
    models::Outpost as OutpostModel,
};
#[cfg(feature = "core")]
use ak_common::Mode;
use ak_common::{Tasks, VERSION, api, authentik_build_hash, tracing::LogFilterHandle};
use arc_swap::ArcSwap;
use eyre::{Error, Result, eyre};
use tokio_retry2::{Retry, RetryError, strategy::LinearBackoff};
use tracing::{debug, info, instrument, warn};
use uuid::Uuid;

pub(crate) mod event;
#[cfg(feature = "proxy")]
pub(crate) mod proxy;

pub(crate) trait Outpost: Send + Sync + Sized {
    const OUTPOST_TYPE: &'static str;
    type Cli: Send + Sync;

    async fn new(controller: Arc<OutpostController>) -> Result<Self>;

    fn start(self: Arc<Self>, tasks: &mut Tasks) -> Result<()>;
    fn refresh(&self) -> impl Future<Output = Result<()>> + Send;

    fn end_session(&self, event: event::EventSessionEnd)
    -> impl Future<Output = Result<()>> + Send;
}

#[derive(Debug)]
pub(crate) struct OutpostController {
    api_config: Arc<ArcSwap<Configuration>>,
    reload_trust: bool,
    outpost: ArcSwap<OutpostModel>,
    instance_uuid: Uuid,
    reload_offset: Duration,
    m_info: metrics::Gauge,
    m_last_update: metrics::Gauge,
    m_connection: metrics::Gauge,
}

impl OutpostController {
    #[instrument(skip_all)]
    async fn get_outpost(
        api_config: &ArcSwap<Configuration>,
        reload_trust: bool,
    ) -> Result<OutpostModel> {
        let retry_strategy = LinearBackoff::from_millis(500).max_delay(Duration::from_secs(5));
        let retrieve_outposts = async || {
            // A retry with the old client cannot recover after the server changes CA.
            // Replace only the HTTPS transport. Keep the original API endpoint and credentials.
            let mut config = api_config.load_full();
            if reload_trust {
                let client = tokio::task::spawn_blocking(|| reqwest::Client::builder().build())
                    .await
                    .map_err(|e| RetryError::permanent(Error::new(e)))?
                    .map_err(|e| RetryError::transient(Error::new(e)))?;
                Arc::make_mut(&mut config).client =
                    reqwest_middleware::ClientBuilder::new(client).build();
            }
            outposts_instances_list(
                &config, None, None, None, None, None, None, None, None, None, None, None, None,
            )
            .await
            .map_err(Error::new)
            .map(|response| (response, config))
            .map_err(RetryError::transient)
        };
        let retry_notify = |err: &Error, _duration| {
            warn!(
                ?err,
                "Failed to fetch outpost from API, retrying in 3 seconds"
            );
        };

        let (outposts, config) =
            Retry::spawn_notify(retry_strategy, retrieve_outposts, retry_notify).await?;

        let Some(outpost) = outposts.results.into_iter().next() else {
            return Err(eyre!(
                "No outposts found with given token, ensure the given token corresponds to an \
                 authentik Outpost"
            ));
        };
        debug!(outpost = outpost.name, "fetched outpost configuration");

        if reload_trust {
            api_config.store(config);
        }
        Ok(outpost)
    }

    #[instrument(skip_all)]
    async fn new<O: Outpost>() -> Result<Self> {
        let (detected_as_embedded, api_config) = {
            #[cfg(not(feature = "core"))]
            {
                (false, api::make_config()?)
            }

            #[cfg(feature = "core")]
            {
                if Mode::is_core() {
                    (
                        true,
                        api::make_config_embedded(crate::server::socket_path())?,
                    )
                } else {
                    (false, api::make_config()?)
                }
            }
        };

        let reload_trust = api_config.base_path.starts_with("https://")
            && !ak_common::config::get().insecure.unwrap_or(false);
        let api_config = Arc::new(ArcSwap::from_pointee(api_config));
        let outpost = Self::get_outpost(&api_config, reload_trust).await?;
        let instance_uuid = Uuid::new_v4();

        let m_labels = [
            ("outpost_name", outpost.name.clone()),
            ("outpost_type", O::OUTPOST_TYPE.to_owned()),
            ("uuid", instance_uuid.to_string()),
            ("version", VERSION.to_owned()),
            ("build", authentik_build_hash(None)),
        ];
        metrics::describe_gauge!("authentik_outpost_info", "Outpost info");
        let m_info = metrics::gauge!("authentik_outpost_info", &m_labels);
        metrics::describe_gauge!("authentik_outpost_last_update", "Time of last update");
        let m_last_update = metrics::gauge!("authentik_outpost_last_update", &m_labels);
        metrics::describe_gauge!("authentik_outpost_connection", "Connection status");
        let m_connection = metrics::gauge!("authentik_outpost_connection", &m_labels);

        let reload_offset = Duration::from_secs(rand::random_range(0..10));
        let controller = Self {
            api_config,
            reload_trust,
            outpost: ArcSwap::from_pointee(outpost),
            instance_uuid,
            reload_offset,
            m_info,
            m_last_update,
            m_connection,
        };

        if detected_as_embedded && !controller.is_embedded() {
            return Err(eyre!(
                "We think we are running as embedded, but the outpost returned by the API is not \
                 the embedded outpost."
            ));
        }

        info!(embedded = controller.is_embedded(), "outpost mode");
        debug!(?reload_offset, "HA Reload offset");

        Ok(controller)
    }

    fn is_embedded(&self) -> bool {
        self.outpost
            .load()
            .managed
            .as_ref()
            .and_then(|m| m.as_deref())
            .is_some_and(|m| m == "goauthentik.io/outposts/embedded")
    }

    async fn refresh(&self) -> Result<()> {
        // A live watch must resume processing events even when the API is unavailable.
        let outpost = tokio::time::timeout(
            event::HEARTBEAT_INTERVAL,
            Self::get_outpost(&self.api_config, self.reload_trust),
        )
        .await??;
        self.outpost.swap(Arc::new(outpost));
        Ok(())
    }
}

#[instrument(skip_all)]
pub(crate) async fn start<O: Outpost + 'static>(
    _cli: O::Cli,
    tasks: &mut Tasks,
    log_filter_handle: Option<LogFilterHandle>,
) -> Result<Arc<O>> {
    let controller = Arc::new(OutpostController::new::<O>().await?);
    let outpost = Arc::new(O::new(Arc::clone(&controller)).await?);

    if let Some(handle) = log_filter_handle
        && let Some(new_log_level) = controller.outpost.load().config.get("log_level")
        && let Some(new_log_level) = new_log_level.as_str()
    {
        handle.set_log_level(new_log_level)?;
    }

    event::start(tasks, Arc::clone(&controller), Arc::clone(&outpost))?;
    Arc::clone(&outpost).start(tasks)?;
    controller.m_info.set(1_u8);

    Ok(outpost)
}
