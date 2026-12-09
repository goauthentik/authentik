//! Kerberos outpost: runs an MIT Kerberos KDC for a realm managed by authentik.
//!
//! authentik owns the realm configuration. The outpost renders it into `kdc.conf` and
//! `krb5.conf`, creates the stock MIT principal database on its persistent volume, and
//! supervises `krb5kdc`. It never sees principal keys; those stay in the MIT database.

use std::{
    env,
    net::{SocketAddr, TcpStream},
    path::PathBuf,
    sync::Arc,
};

use ak_client::apis::outposts_api::outposts_kerberos_list;
use ak_common::{Tasks, api::fetch_all};
use argh::FromArgs;
use eyre::{Result, eyre};
use nix::sys::stat::{Mode, umask};
use tokio::{sync::watch, time::Duration};
use tracing::{debug, error, info, instrument, warn};

use self::{config::RealmConfig, supervisor::RestartPolicy};
use crate::outpost::{Outpost, OutpostController};

mod config;
mod database;
mod render;
mod supervisor;

/// Port `krb5kdc` listens on, for both TCP and UDP. The container runs unprivileged, so the
/// deployment maps it to port 88.
pub(crate) const KDC_PORT: u16 = 8888;

/// Where the realm's principal database and stash file live: the outpost's persistent volume.
const DATA_DIR: &str = "/data";

#[derive(Debug, Default, FromArgs, PartialEq, Eq)]
/// Run the authentik Kerberos outpost.
#[argh(subcommand, name = "kerberos")]
#[expect(
    clippy::empty_structs_with_brackets,
    reason = "argh doesn't support unit structs"
)]
pub(crate) struct Cli {}

/// Filesystem locations the outpost uses.
#[derive(Debug, Clone)]
pub(crate) struct Paths {
    /// Parent of the per-realm database directories.
    pub(crate) data_dir: PathBuf,
    /// Rendered `krb5.conf`.
    pub(crate) krb5_config: PathBuf,
    /// Rendered `kdc.conf`.
    pub(crate) kdc_profile: PathBuf,
    pub(crate) krb5kdc: PathBuf,
    pub(crate) kdb5_util: PathBuf,
}

impl Paths {
    /// Config files go where `KRB5_CONFIG` and `KRB5_KDC_PROFILE` point, so that
    /// `kadmin.local` run inside the container uses the same files. The image sets both.
    fn from_env() -> Self {
        let run_dir = env::temp_dir().join("authentik-kerberos");
        Self {
            data_dir: PathBuf::from(DATA_DIR),
            krb5_config: env::var_os("KRB5_CONFIG")
                .map_or_else(|| run_dir.join("krb5.conf"), PathBuf::from),
            kdc_profile: env::var_os("KRB5_KDC_PROFILE")
                .map_or_else(|| run_dir.join("kdc.conf"), PathBuf::from),
            krb5kdc: PathBuf::from("krb5kdc"),
            kdb5_util: PathBuf::from("kdb5_util"),
        }
    }

    pub(crate) fn realm_dir(&self, realm: &str) -> PathBuf {
        self.data_dir.join(realm)
    }

    pub(crate) fn principal_database(&self, realm: &str) -> PathBuf {
        self.realm_dir(realm).join("principal")
    }

    pub(crate) fn stash(&self, realm: &str) -> PathBuf {
        self.realm_dir(realm).join("stash")
    }
}

/// Check that the KDC accepts connections.
pub(crate) fn healthcheck() -> Result<()> {
    TcpStream::connect_timeout(
        &SocketAddr::from(([127, 0, 0, 1], KDC_PORT)),
        Duration::from_secs(2),
    )
    .map_err(|err| eyre!("KDC isn't accepting connections: {err}"))?;
    Ok(())
}

#[derive(Debug)]
pub(crate) struct KerberosOutpost {
    controller: Arc<OutpostController>,
    config_tx: watch::Sender<Option<RealmConfig>>,
    paths: Paths,
}

impl Outpost for KerberosOutpost {
    type Cli = Cli;

    const OUTPOST_TYPE: &'static str = "kerberos";

    #[instrument(skip_all)]
    async fn new(controller: Arc<OutpostController>) -> Result<Self> {
        // Everything this process and its children create (config, principal database, stash)
        // is for the outpost user only.
        umask(Mode::from_bits_truncate(0o077));
        Ok(Self {
            controller,
            config_tx: watch::channel(None).0,
            paths: Paths::from_env(),
        })
    }

    fn start(self: Arc<Self>, tasks: &mut Tasks) -> Result<()> {
        let arbiter = tasks.arbiter();
        let config_rx = self.config_tx.subscribe();
        let paths = self.paths.clone();
        tasks
            .build_task()
            .name(&format!("{}::supervise", module_path!()))
            .spawn(async move {
                let result = supervisor::supervise(
                    config_rx,
                    paths,
                    RestartPolicy::default(),
                    arbiter.shutdown(),
                )
                .await;
                if let Err(err) = &result {
                    error!(?err, "KDC supervisor failed, shutting down");
                    arbiter.do_fast_shutdown().await;
                }
                result
            })?;
        Ok(())
    }

    #[instrument(skip_all)]
    async fn refresh(&self) -> Result<()> {
        let realms = fetch_all(
            |page| {
                outposts_kerberos_list(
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
        .inspect_err(|err| error!(?err, "failed to fetch realm configuration"))?;
        debug!(count = realms.len(), "fetched realm configuration");

        let mut realms = realms.into_iter();
        let Some(realm) = realms.next() else {
            warn!(
                "no Kerberos provider assigned to this outpost, check the outpost configuration \
                 in authentik"
            );
            self.config_tx.send_replace(None);
            return Ok(());
        };
        if realms.next().is_some() {
            return Err(eyre!(
                "more than one Kerberos provider assigned to this outpost, a Kerberos outpost \
                 serves a single realm"
            ));
        }
        let config = RealmConfig::try_from(realm)?;
        let changed = self.config_tx.send_if_modified(|current| {
            if current.as_ref() == Some(&config) {
                return false;
            }
            *current = Some(config.clone());
            true
        });
        if changed {
            info!(realm = config.realm, "loaded realm configuration");
        }
        Ok(())
    }

    fn end_session(
        &self,
        event: super::event::EventSessionEnd,
    ) -> impl Future<Output = Result<()>> + Send {
        debug!(
            session_id = event.session_id,
            "ignoring session end, the KDC doesn't track authentik sessions"
        );
        std::future::ready(Ok(()))
    }
}
