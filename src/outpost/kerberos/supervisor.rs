//! Supervision of the `krb5kdc` process.
//!
//! The supervisor waits for the first realm configuration, prepares the config and database,
//! and runs `krb5kdc` in the foreground. It restarts the KDC when the configuration changes and
//! when it exits unexpectedly, with exponential backoff. After too many consecutive failures it
//! gives up and returns an error, so the container exits and Docker or Kubernetes restarts it.
//!
//! Before anything else it starts answering the `kdcpolicy` plugin on the policy socket, and
//! keeps doing so across KDC restarts, so `krb5kdc` never runs without someone to ask.

use std::{
    path::PathBuf,
    process::{ExitStatus, Stdio},
    sync::Arc,
};

use eyre::{Result, WrapErr as _, eyre};
use nix::{
    sys::signal::{Signal, kill},
    unistd::Pid,
};
use tokio::{
    io::{AsyncBufReadExt as _, AsyncRead, BufReader},
    process::{Child, Command},
    sync::{oneshot, watch},
    time::{Duration, Instant, sleep, timeout},
};
use tracing::{info, warn};

use super::{Paths, config::RealmConfig, database, policy::Decisions, policy_socket};

/// When and how often to restart `krb5kdc`.
#[derive(Debug, Clone, Copy)]
pub(crate) struct RestartPolicy {
    /// Delay before the first restart after a failure.
    pub(crate) initial_backoff: Duration,
    /// Upper bound for the delay between restarts.
    pub(crate) max_backoff: Duration,
    /// How many consecutive failures to tolerate before giving up.
    pub(crate) max_failures: u32,
    /// A run at least this long resets the failure count.
    pub(crate) stable_after: Duration,
    /// How long to wait for `krb5kdc` to exit after SIGTERM before killing it.
    pub(crate) stop_timeout: Duration,
}

impl Default for RestartPolicy {
    fn default() -> Self {
        Self {
            initial_backoff: Duration::from_secs(1),
            max_backoff: Duration::from_secs(30),
            max_failures: 5,
            stable_after: Duration::from_secs(60),
            stop_timeout: Duration::from_secs(10),
        }
    }
}

enum Outcome {
    Exited(std::io::Result<ExitStatus>),
    Reconfigure(Option<RealmConfig>),
    Shutdown,
}

fn forward_output<R: AsyncRead + Unpin + Send + 'static>(stream: R) {
    tokio::spawn(async move {
        let mut lines = BufReader::new(stream).lines();
        while let Ok(Some(line)) = lines.next_line().await {
            info!(target: "krb5kdc", "{line}");
        }
    });
}

/// The policy socket, answered for as long as this lives. Dropping it stops the listener and
/// removes the socket file.
struct PolicySocket {
    path: PathBuf,
    _stop: oneshot::Sender<()>,
}

impl PolicySocket {
    fn start(path: PathBuf, decisions: Arc<Decisions>) -> Result<Self> {
        let listener = policy_socket::bind(&path)?;
        let (stop, stopped) = oneshot::channel::<()>();
        tokio::spawn(policy_socket::serve(listener, decisions, async move {
            let _ = stopped.await;
        }));
        info!(path = %path.display(), "answering the KDC policy plugin");
        Ok(Self { path, _stop: stop })
    }
}

impl Drop for PolicySocket {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

/// krb5 skips a `[plugins]` module it can't load and runs without it, which would issue tickets
/// without any authentik policy. Refuse to start the KDC if the plugin isn't there.
fn check_plugin(paths: &Paths) -> Result<()> {
    let plugin = &paths.kdcpolicy_plugin;
    let metadata = std::fs::metadata(plugin).wrap_err_with(|| {
        format!(
            "the KDC policy plugin {} is missing, refusing to start krb5kdc without it",
            plugin.display()
        )
    })?;
    if !metadata.is_file() {
        return Err(eyre!(
            "the KDC policy plugin {} isn't a file, refusing to start krb5kdc without it",
            plugin.display()
        ));
    }
    Ok(())
}

fn spawn_kdc(config: &RealmConfig, paths: &Paths) -> Result<Child> {
    check_plugin(paths)?;
    info!(realm = config.realm, "starting krb5kdc");
    let mut child = Command::new(&paths.krb5kdc)
        // -n: stay in the foreground
        .args(["-n", "-r", &config.realm])
        .env("KRB5_CONFIG", &paths.krb5_config)
        .env("KRB5_KDC_PROFILE", &paths.kdc_profile)
        .env(policy_socket::SOCKET_ENV, &paths.kdcpolicy_socket)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true)
        .spawn()
        .wrap_err_with(|| format!("failed to start {}", paths.krb5kdc.display()))?;
    if let Some(stdout) = child.stdout.take() {
        forward_output(stdout);
    }
    if let Some(stderr) = child.stderr.take() {
        forward_output(stderr);
    }
    Ok(child)
}

async fn stop_kdc(child: &mut Child, stop_timeout: Duration) -> Result<()> {
    if let Some(pid) = child.id() {
        info!(pid, "stopping krb5kdc");
        kill(Pid::from_raw(i32::try_from(pid)?), Signal::SIGTERM)?;
        if timeout(stop_timeout, child.wait()).await.is_ok() {
            return Ok(());
        }
        warn!(pid, "krb5kdc didn't stop in time, killing it");
    }
    child.kill().await?;
    Ok(())
}

/// Wait until the configuration changes to a different realm configuration.
///
/// Returns `None` when the sender is gone. A configuration that's equal to the current one, or
/// empty (no realm assigned any more), doesn't restart the KDC.
async fn next_config(
    config_rx: &mut watch::Receiver<Option<RealmConfig>>,
    current: &RealmConfig,
) -> Option<RealmConfig> {
    loop {
        config_rx.changed().await.ok()?;
        let config = config_rx.borrow_and_update().clone();
        match config {
            Some(new) if &new != current => return Some(new),
            Some(_) => {}
            None => warn!("no realm assigned to this outpost any more, keeping the KDC running"),
        }
    }
}

/// Answer the policy plugin from `decisions`, and run and supervise `krb5kdc`, until `shutdown`
/// completes.
pub(crate) async fn supervise<S: Future<Output = ()>>(
    mut config_rx: watch::Receiver<Option<RealmConfig>>,
    paths: Paths,
    policy: RestartPolicy,
    decisions: Arc<Decisions>,
    shutdown: S,
) -> Result<()> {
    tokio::pin!(shutdown);
    let _policy_socket = PolicySocket::start(paths.kdcpolicy_socket.clone(), decisions)?;

    info!("waiting for the realm configuration");
    let mut current = loop {
        let config = config_rx.borrow_and_update().clone();
        if let Some(config) = config {
            break config;
        }
        tokio::select! {
            changed = config_rx.changed() => if changed.is_err() { return Ok(()) },
            () = &mut shutdown => return Ok(()),
        }
    };

    let mut failures = 0_u32;
    let mut backoff = policy.initial_backoff;
    loop {
        // Race the (potentially slow) database preparation against shutdown, so a SIGTERM
        // during it exits promptly instead of waiting for the container's grace period.
        // Dropping the future kills any kdb5_util it spawned.
        tokio::select! {
            result = database::prepare(&current, &paths) => result?,
            () = &mut shutdown => return Ok(()),
        }
        let mut child = spawn_kdc(&current, &paths)?;
        let started = Instant::now();

        let outcome = tokio::select! {
            status = child.wait() => Outcome::Exited(status),
            config = next_config(&mut config_rx, &current) => Outcome::Reconfigure(config),
            () = &mut shutdown => Outcome::Shutdown,
        };

        match outcome {
            Outcome::Shutdown | Outcome::Reconfigure(None) => {
                stop_kdc(&mut child, policy.stop_timeout).await?;
                return Ok(());
            }
            Outcome::Reconfigure(Some(config)) => {
                info!(
                    realm = config.realm,
                    "realm configuration changed, restarting krb5kdc"
                );
                stop_kdc(&mut child, policy.stop_timeout).await?;
                current = config;
                failures = 0;
                backoff = policy.initial_backoff;
            }
            Outcome::Exited(status) => {
                let status = status?;
                if started.elapsed() >= policy.stable_after {
                    failures = 0;
                    backoff = policy.initial_backoff;
                }
                failures += 1;
                if failures > policy.max_failures {
                    return Err(eyre!(
                        "krb5kdc exited {failures} times in a row, last with {status}, giving up"
                    ));
                }
                warn!(%status, ?backoff, failures, "krb5kdc exited, restarting");
                tokio::select! {
                    () = sleep(backoff) => {},
                    () = &mut shutdown => return Ok(()),
                }
                backoff = backoff.saturating_mul(2).min(policy.max_backoff);
                let config = config_rx.borrow_and_update().clone();
                if let Some(config) = config {
                    current = config;
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{path::Path, sync::Arc};

    use tempfile::TempDir;
    use tokio::{
        sync::{oneshot, watch},
        task::JoinHandle,
        time::{Duration, Instant, sleep},
    };

    use super::{RestartPolicy, supervise};
    use crate::outpost::kerberos::{
        config::RealmConfig,
        database::tests::{test_paths, wait_until_stopped, write_script},
        policy::{
            Decisions, Verdict,
            tests::{COMPUTED_AT, REALM, fixture},
        },
        policy_socket::{RESPONSE_LEN, encode_request, encode_response},
    };

    fn policy() -> RestartPolicy {
        RestartPolicy {
            initial_backoff: Duration::from_millis(10),
            max_backoff: Duration::from_millis(40),
            max_failures: 3,
            stable_after: Duration::from_secs(60),
            stop_timeout: Duration::from_secs(5),
        }
    }

    fn config(max_life: u64) -> RealmConfig {
        RealmConfig::new("EXAMPLE.COM".to_owned(), max_life, 604_800).expect("valid config")
    }

    /// A fake krb5kdc that records each start and SIGTERM, then runs until stopped.
    fn long_running_kdc(dir: &Path) -> std::path::PathBuf {
        write_script(
            dir,
            "krb5kdc",
            &format!(
                "echo \"$$ $*\" >> {starts}\ntrap 'echo \"$$ term\" >> {events}; exit 0' \
                 TERM\nwhile :; do sleep 0.05; done",
                starts = dir.join("starts").display(),
                events = dir.join("events").display(),
            ),
        )
    }

    fn lines(path: &Path) -> Vec<String> {
        std::fs::read_to_string(path)
            .unwrap_or_default()
            .lines()
            .map(str::to_owned)
            .collect()
    }

    async fn wait_for(what: &str, condition: impl Fn() -> bool) {
        let deadline = Instant::now() + Duration::from_secs(10);
        while !condition() {
            assert!(Instant::now() < deadline, "timed out waiting for {what}");
            sleep(Duration::from_millis(20)).await;
        }
    }

    struct Harness {
        dir: TempDir,
        config_tx: watch::Sender<Option<RealmConfig>>,
        shutdown_tx: Option<oneshot::Sender<()>>,
        handle: JoinHandle<eyre::Result<()>>,
    }

    fn start(dir: TempDir, krb5kdc: std::path::PathBuf, initial: Option<RealmConfig>) -> Harness {
        let mut paths = test_paths(dir.path());
        paths.krb5kdc = krb5kdc;
        let (config_tx, config_rx) = watch::channel(initial);
        let (shutdown_tx, shutdown_rx) = oneshot::channel::<()>();
        let handle = tokio::spawn(supervise(
            config_rx,
            paths,
            policy(),
            Arc::new(Decisions::default()),
            async move {
                let _ = shutdown_rx.await;
            },
        ));
        Harness {
            dir,
            config_tx,
            shutdown_tx: Some(shutdown_tx),
            handle,
        }
    }

    #[tokio::test]
    async fn waits_for_config_then_starts() {
        let dir = TempDir::new().expect("tempdir");
        let kdc = long_running_kdc(dir.path());
        let mut harness = start(dir, kdc, None);
        let starts = harness.dir.path().join("starts");

        sleep(Duration::from_millis(200)).await;
        assert_eq!(
            lines(&starts),
            Vec::<String>::new(),
            "started without a config"
        );

        harness.config_tx.send_replace(Some(config(36000)));
        wait_for("krb5kdc to start", || lines(&starts).len() == 1).await;
        assert!(lines(&starts)[0].ends_with("-n -r EXAMPLE.COM"));

        harness
            .shutdown_tx
            .take()
            .expect("shutdown")
            .send(())
            .expect("send");
        harness.handle.await.expect("join").expect("supervise");
        assert_eq!(lines(&harness.dir.path().join("events")).len(), 1);
    }

    #[tokio::test]
    async fn restarts_on_config_change_only() {
        let dir = TempDir::new().expect("tempdir");
        let kdc = long_running_kdc(dir.path());
        let mut harness = start(dir, kdc, Some(config(36000)));
        let starts = harness.dir.path().join("starts");
        let events = harness.dir.path().join("events");
        wait_for("krb5kdc to start", || lines(&starts).len() == 1).await;
        let kdc_conf = test_paths(harness.dir.path()).kdc_profile;
        assert!(
            std::fs::read_to_string(&kdc_conf)
                .expect("kdc.conf")
                .contains("max_life = 36000\n")
        );

        // The same config again doesn't restart
        harness.config_tx.send_replace(Some(config(36000)));
        // Neither does losing the realm assignment
        harness.config_tx.send_replace(None);
        sleep(Duration::from_millis(300)).await;
        assert_eq!(lines(&starts).len(), 1);
        assert_eq!(lines(&events), Vec::<String>::new());

        // A different one does, with the new config rendered
        harness.config_tx.send_replace(Some(config(3600)));
        wait_for("krb5kdc to restart", || lines(&starts).len() == 2).await;
        let first_pid = lines(&starts)[0].split(' ').next().map(str::to_owned);
        let second_pid = lines(&starts)[1].split(' ').next().map(str::to_owned);
        assert_ne!(first_pid, second_pid);
        assert_eq!(
            lines(&events),
            vec![format!("{} term", first_pid.expect("pid"))]
        );
        assert!(
            std::fs::read_to_string(&kdc_conf)
                .expect("kdc.conf")
                .contains("max_life = 3600\n")
        );

        harness
            .shutdown_tx
            .take()
            .expect("shutdown")
            .send(())
            .expect("send");
        harness.handle.await.expect("join").expect("supervise");
    }

    #[tokio::test]
    async fn restarts_after_crash() {
        let dir = TempDir::new().expect("tempdir");
        let counter = dir.path().join("crashes");
        // Crash on the first start, then keep running
        let kdc = write_script(
            dir.path(),
            "krb5kdc",
            &format!(
                "echo \"$$ $*\" >> {starts}\nif [ ! -e {counter} ]; then touch {counter}; exit 1; \
                 fi\ntrap 'exit 0' TERM\nwhile :; do sleep 0.05; done",
                starts = dir.path().join("starts").display(),
                counter = counter.display(),
            ),
        );
        let mut harness = start(dir, kdc, Some(config(36000)));
        let starts = harness.dir.path().join("starts");
        wait_for("krb5kdc to restart", || lines(&starts).len() == 2).await;
        assert!(!harness.handle.is_finished());

        harness
            .shutdown_tx
            .take()
            .expect("shutdown")
            .send(())
            .expect("send");
        harness.handle.await.expect("join").expect("supervise");
    }

    #[tokio::test]
    async fn gives_up_after_crash_loop() {
        let dir = TempDir::new().expect("tempdir");
        let kdc = write_script(
            dir.path(),
            "krb5kdc",
            &format!(
                "echo \"$$ $*\" >> {starts}\nexit 1",
                starts = dir.path().join("starts").display()
            ),
        );
        let harness = start(dir, kdc, Some(config(36000)));
        let err = harness
            .handle
            .await
            .expect("join")
            .expect_err("kept restarting a crashing KDC");
        assert!(err.to_string().contains("exited 4 times in a row"), "{err}");
        // max_failures restarts after the first start
        assert_eq!(lines(&harness.dir.path().join("starts")).len(), 4);
    }

    #[tokio::test]
    async fn shutdown_interrupts_backoff() {
        let dir = TempDir::new().expect("tempdir");
        let mut paths_policy = policy();
        paths_policy.initial_backoff = Duration::from_secs(30);
        let kdc = write_script(
            dir.path(),
            "krb5kdc",
            &format!(
                "echo start >> {starts}\nexit 1",
                starts = dir.path().join("starts").display()
            ),
        );
        let mut paths = test_paths(dir.path());
        paths.krb5kdc = kdc;
        let (_config_tx, config_rx) = watch::channel(Some(config(36000)));
        let (shutdown_tx, shutdown_rx) = oneshot::channel::<()>();
        let handle = tokio::spawn(supervise(
            config_rx,
            paths,
            paths_policy,
            Arc::new(Decisions::default()),
            async move {
                let _ = shutdown_rx.await;
            },
        ));
        let starts = dir.path().join("starts");
        wait_for("krb5kdc to start", || lines(&starts).len() == 1).await;
        sleep(Duration::from_millis(200)).await;
        // The KDC is in its 30 second backoff now; shutdown doesn't wait for it
        shutdown_tx.send(()).expect("send");
        tokio::time::timeout(Duration::from_secs(5), handle)
            .await
            .expect("shutdown didn't interrupt the backoff")
            .expect("join")
            .expect("supervise");
        assert_eq!(lines(&starts).len(), 1);
    }

    #[tokio::test]
    async fn shutdown_interrupts_database_preparation() {
        let dir = TempDir::new().expect("tempdir");
        let mut paths = test_paths(dir.path());
        // A kdb5_util that never finishes preparing the database
        let pid_file = dir.path().join("kdb5_util.pid");
        paths.kdb5_util = write_script(
            dir.path(),
            "kdb5_util_slow",
            &format!("echo $$ > {}\nexec sleep 30", pid_file.display()),
        );
        let (_config_tx, config_rx) = watch::channel(Some(config(36000)));
        let (shutdown_tx, shutdown_rx) = oneshot::channel::<()>();
        let handle = tokio::spawn(supervise(
            config_rx,
            paths,
            policy(),
            Arc::new(Decisions::default()),
            async move {
                let _ = shutdown_rx.await;
            },
        ));

        wait_for("kdb5_util to start", || pid_file.exists()).await;
        // The preparation is interrupted, and with it the kdb5_util it spawned
        shutdown_tx.send(()).expect("send");
        tokio::time::timeout(Duration::from_secs(5), handle)
            .await
            .expect("shutdown didn't interrupt the database preparation")
            .expect("join")
            .expect("supervise");
        let pid = std::fs::read_to_string(&pid_file)
            .expect("pid file")
            .trim()
            .parse()
            .expect("pid");
        wait_until_stopped(pid).await;
    }

    #[tokio::test]
    async fn kill_escalation_stops_an_unresponsive_kdc() {
        let dir = TempDir::new().expect("tempdir");
        let starts = dir.path().join("starts");
        // Ignores SIGTERM, so only the SIGKILL escalation can stop it
        let kdc = write_script(
            dir.path(),
            "krb5kdc",
            &format!(
                "echo \"$$ $*\" >> {starts}\ntrap '' TERM\nwhile :; do sleep 0.05; done",
                starts = starts.display()
            ),
        );
        let mut paths = test_paths(dir.path());
        paths.krb5kdc = kdc;
        let mut stop_policy = policy();
        stop_policy.stop_timeout = Duration::from_millis(300);
        let (_config_tx, config_rx) = watch::channel(Some(config(36000)));
        let (shutdown_tx, shutdown_rx) = oneshot::channel::<()>();
        let handle = tokio::spawn(supervise(
            config_rx,
            paths,
            stop_policy,
            Arc::new(Decisions::default()),
            async move {
                let _ = shutdown_rx.await;
            },
        ));

        wait_for("krb5kdc to start", || lines(&starts).len() == 1).await;
        let pid = lines(&starts)[0]
            .split(' ')
            .next()
            .expect("pid")
            .parse()
            .expect("pid");
        shutdown_tx.send(()).expect("send");
        tokio::time::timeout(Duration::from_secs(10), handle)
            .await
            .expect("shutdown didn't stop the unresponsive KDC")
            .expect("join")
            .expect("supervise");
        wait_until_stopped(pid).await;
    }

    /// The fake krb5kdc sees the socket in its environment, and the socket already answers when
    /// it starts. The socket goes away with the supervisor.
    #[tokio::test]
    async fn kdc_gets_the_policy_socket() {
        let dir = TempDir::new().expect("tempdir");
        let env = dir.path().join("env");
        let kdc = write_script(
            dir.path(),
            "krb5kdc",
            &format!(
                "echo \"socket=$AUTHENTIK_KDCPOLICY_SOCKET\" >> {env}\nif [ -S \
                 \"$AUTHENTIK_KDCPOLICY_SOCKET\" ]; then echo listening >> {env}; fi\ntrap 'exit \
                 0' TERM\nwhile :; do sleep 0.05; done",
                env = env.display(),
            ),
        );
        let mut paths = test_paths(dir.path());
        paths.krb5kdc = kdc;
        let socket = paths.kdcpolicy_socket.clone();
        let decisions = Arc::new(Decisions::with_clock(Box::new(|| {
            COMPUTED_AT + time::Duration::seconds(60)
        })));
        decisions.apply_fetch(Ok(Some(fixture("realm"))), REALM);
        let (_config_tx, config_rx) = watch::channel(Some(config(36000)));
        let (shutdown_tx, shutdown_rx) = oneshot::channel::<()>();
        let handle = tokio::spawn(supervise(
            config_rx,
            paths,
            policy(),
            Arc::clone(&decisions),
            async move {
                let _ = shutdown_rx.await;
            },
        ));

        wait_for("krb5kdc to start", || lines(&env).len() == 2).await;
        assert_eq!(
            lines(&env),
            vec![
                format!("socket={}", socket.display()),
                "listening".to_owned()
            ]
        );

        // The supervisor's socket answers with the decisions it was given
        let response = tokio::task::spawn_blocking({
            let socket = socket.clone();
            move || {
                use std::io::{Read as _, Write as _};
                let mut stream = std::os::unix::net::UnixStream::connect(&socket).expect("connect");
                stream
                    .write_all(&encode_request(
                        crate::outpost::kerberos::policy::Kind::As,
                        "alice@AUTHENTIK.TEST",
                        "krbtgt/AUTHENTIK.TEST@AUTHENTIK.TEST",
                    ))
                    .expect("write");
                let mut response = [0_u8; RESPONSE_LEN];
                stream.read_exact(&mut response).expect("read");
                response
            }
        })
        .await
        .expect("join");
        assert_eq!(response, encode_response(Verdict::Allow));

        shutdown_tx.send(()).expect("send");
        handle.await.expect("join").expect("supervise");
        assert!(!socket.exists(), "socket left behind");
    }

    /// krb5 would silently start without a plugin it can't load, so the supervisor doesn't
    #[tokio::test]
    async fn refuses_to_start_kdc_without_plugin() {
        let dir = TempDir::new().expect("tempdir");
        let kdc = long_running_kdc(dir.path());
        let mut paths = test_paths(dir.path());
        paths.krb5kdc = kdc;
        std::fs::remove_file(&paths.kdcpolicy_plugin).expect("remove plugin");
        let (_config_tx, config_rx) = watch::channel(Some(config(36000)));
        let err = tokio::time::timeout(
            Duration::from_secs(5),
            supervise(
                config_rx,
                paths,
                policy(),
                Arc::new(Decisions::default()),
                std::future::pending(),
            ),
        )
        .await
        .expect("supervisor returned")
        .expect_err("started without the plugin");
        assert!(err.to_string().contains("KDC policy plugin"), "{err}");
        assert_eq!(lines(&dir.path().join("starts")), Vec::<String>::new());
    }
}
