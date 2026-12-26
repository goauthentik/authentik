//! Utilities to run an axum server.

use std::{net, os::unix, path::PathBuf};

use ak_common::arbiter::{Arbiter, Tasks};
use axum::{Extension, Router};
use axum_server::{
    AddrListener as _, Handle, Server,
    accept::DefaultAcceptor,
    tls_rustls::{RustlsAcceptor, RustlsConfig},
};
use eyre::{Result, WrapErr as _};
use tokio::net::{TcpListener, UnixListener};
use tracing::{info, trace};

use crate::{
    accept::{catch_panic::CatchPanicAcceptor, proxy_protocol::ProxyProtocolAcceptor},
    extract::trusted_proxy::TrustedProxy,
};

/// Bind `addr` and register the server for shutdown. Returns `None` if shutdown has started.
async fn bind_net(
    arbiter: &Arbiter,
    name: &str,
    addr: net::SocketAddr,
) -> Result<Option<Server<net::SocketAddr>>> {
    let handle = Handle::new();
    let listener = arbiter
        .add_net_handle(handle.clone(), TcpListener::bind(addr))
        .await
        .wrap_err_with(|| format!("failed to listen on {addr} for {name}"))?;
    if listener.is_none() {
        info!("shutdown has started, not starting {name} server");
    }
    Ok(listener.map(|listener| Server::from_listener(listener).handle(handle)))
}

async fn run_plain(
    arbiter: Arbiter,
    name: &str,
    router: Router,
    addr: net::SocketAddr,
) -> Result<()> {
    info!(addr = addr.to_string(), "starting {name} server");

    let Some(server) = bind_net(&arbiter, name, addr).await? else {
        return Ok(());
    };

    server
        .acceptor(CatchPanicAcceptor::new(
            ProxyProtocolAcceptor::new().acceptor(DefaultAcceptor::new()),
            arbiter.clone(),
        ))
        .serve(router.into_make_service_with_connect_info::<net::SocketAddr>())
        .await
        .wrap_err_with(|| format!("failed to listen on {addr} for {name}"))?;

    Ok(())
}

/// Start a plaintext server.
///
/// `name` is only used for observability purposes and should describe which module is starting the
/// server.
pub fn start_plain(
    tasks: &mut Tasks,
    name: &'static str,
    router: Router,
    addr: net::SocketAddr,
) -> Result<()> {
    let arbiter = tasks.arbiter();
    tasks
        .build_task()
        .name(&format!("{}::run_plain({name}, {addr})", module_path!()))
        .spawn(run_plain(arbiter, name, router, addr))?;
    Ok(())
}

struct UnixSocketGuard(PathBuf);

impl Drop for UnixSocketGuard {
    fn drop(&mut self) {
        trace!(path = ?self.0, "removing socket");
        if let Err(err) = std::fs::remove_file(&self.0) {
            trace!(?err, "failed to remove socket, ignoring");
        }
    }
}

pub(crate) async fn run_unix(
    arbiter: Arbiter,
    name: &str,
    router: Router,
    addr: unix::net::SocketAddr,
) -> Result<()> {
    info!(?addr, "starting {name} server");

    let handle = Handle::new();
    let bind = async {
        let guard = addr.as_pathname().map(|path| {
            trace!(?addr, "removing socket");
            if let Err(err) = std::fs::remove_file(path) {
                trace!(?err, "failed to remove socket, ignoring");
            }
            UnixSocketGuard(path.to_owned())
        });
        let listener = UnixListener::bind_to(addr.clone()).await?;
        Ok((listener, guard))
    };
    let Some((listener, _guard)) = arbiter.add_unix_handle(handle.clone(), bind).await? else {
        info!("shutdown has started, not starting {name} server");
        return Ok(());
    };
    let router = router.layer(Extension(TrustedProxy(true)));

    Server::from_listener(listener)
        .acceptor(CatchPanicAcceptor::new(
            DefaultAcceptor::new(),
            arbiter.clone(),
        ))
        .handle(handle)
        .serve(router.into_make_service())
        .await?;

    Ok(())
}

/// Start a Unix socket server.
///
/// `name` is only used for observability purposes and should describe which module is starting the
/// server.
pub fn start_unix(
    tasks: &mut Tasks,
    name: &'static str,
    router: Router,
    addr: unix::net::SocketAddr,
) -> Result<()> {
    let arbiter = tasks.arbiter();
    tasks
        .build_task()
        .name(&format!("{}::run_unix({name}, {addr:?})", module_path!()))
        .spawn(run_unix(arbiter, name, router, addr))?;
    Ok(())
}

async fn run_tls(
    arbiter: Arbiter,
    name: &str,
    router: Router,
    addr: net::SocketAddr,
    config: RustlsConfig,
) -> Result<()> {
    info!(addr = addr.to_string(), "starting {name} server");

    let Some(server) = bind_net(&arbiter, name, addr).await? else {
        return Ok(());
    };

    server
        .acceptor(CatchPanicAcceptor::new(
            ProxyProtocolAcceptor::new()
                .acceptor(RustlsAcceptor::new(config).acceptor(DefaultAcceptor::new())),
            arbiter.clone(),
        ))
        .serve(router.into_make_service_with_connect_info::<net::SocketAddr>())
        .await
        .wrap_err_with(|| format!("failed to listen on {addr} for {name}"))?;

    Ok(())
}

/// Start a TLS server.
///
/// `name` is only used for observability purposes and should describe which module is starting the
/// server.
pub fn start_tls(
    tasks: &mut Tasks,
    name: &'static str,
    router: Router,
    addr: net::SocketAddr,
    config: RustlsConfig,
) -> Result<()> {
    let arbiter = tasks.arbiter();
    tasks
        .build_task()
        .name(&format!("{}::run_tls({name}, {addr})", module_path!()))
        .spawn(run_tls(arbiter, name, router, addr, config))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::{io, net, os::unix, time::Duration};

    use ak_common::{Arbiter, Tasks};
    use axum::Router;
    use tempfile::tempdir_in;
    use tokio::time::timeout;

    use super::{run_plain, run_unix};

    #[tokio::test]
    async fn plain_bind_error_names_address_and_server() {
        let tasks = Tasks::new().expect("failed to create tasks");
        let taken = net::TcpListener::bind("127.0.0.1:0").expect("failed to bind test listener");
        let addr = taken
            .local_addr()
            .expect("failed to get test listener address");

        let err = run_plain(tasks.arbiter(), "worker", Router::new(), addr)
            .await
            .expect_err("binding a used address should fail");

        assert_eq!(
            err.to_string(),
            format!("failed to listen on {addr} for worker")
        );
        let cause = err
            .root_cause()
            .downcast_ref::<io::Error>()
            .expect("root cause should be an io::Error");
        assert_eq!(cause.kind(), io::ErrorKind::AddrInUse);
    }

    async fn arbiter_after_shutdown(graceful: bool) -> Arbiter {
        let arbiter = Tasks::new().expect("failed to create tasks").arbiter();
        if graceful {
            arbiter.do_graceful_shutdown().await;
        } else {
            arbiter.do_fast_shutdown().await;
        }
        arbiter
    }

    #[tokio::test]
    async fn plain_server_does_not_start_after_shutdown() {
        // The address is in use, so an attempt to bind it returns an error.
        let taken = net::TcpListener::bind("127.0.0.1:0").expect("failed to bind test listener");
        let addr = taken
            .local_addr()
            .expect("failed to get test listener address");

        for graceful in [false, true] {
            let arbiter = arbiter_after_shutdown(graceful).await;
            run_plain(arbiter, "test", Router::new(), addr)
                .await
                .expect("server should not bind after shutdown");
        }
    }

    #[tokio::test]
    async fn unix_server_does_not_start_after_shutdown() {
        // A long TMPDIR can exceed the length limit of a socket path.
        let dir = tempdir_in("/tmp").expect("failed to create tempdir");
        let path = dir.path().join("s");
        std::fs::write(&path, "in use").expect("failed to write file");
        let addr = unix::net::SocketAddr::from_pathname(&path).expect("invalid socket address");

        for graceful in [false, true] {
            let arbiter = arbiter_after_shutdown(graceful).await;
            timeout(
                Duration::from_secs(2),
                run_unix(arbiter, "test", Router::new(), addr.clone()),
            )
            .await
            .expect("server did not stop")
            .expect("server should not fail");
            let content = std::fs::read_to_string(&path).expect("the existing file must stay");
            assert_eq!(content, "in use");
        }
    }
}
