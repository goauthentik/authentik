//! Run the real event handshake in a separate process for each trust policy.
//! Never change process-wide certificate variables in the parallel test runner.

use std::{env, fs, process::Command, sync::Arc, time::Duration};

use eyre::{Result, ensure};
use rcgen::{BasicConstraints, CertificateParams, IsCa, Issuer, KeyPair};
use rustls::{CertificateError, ServerConfig, pki_types::PrivatePkcs8KeyDer};
use tokio::{
    net::{TcpListener, UnixStream},
    time::timeout,
};
use tokio_rustls::TlsAcceptor;
use tokio_tungstenite::{accept_async, tungstenite::client::IntoClientRequest as _};

use super::{WsError, connect_events};

const CASE: &str = "AK_TEST_EVENT_TRUST";
const BUNDLE: &str = "roots.pem";
const DIRECTORY: &str = "certs";

#[test]
fn event_trust() -> Result<()> {
    if let Ok(case) = env::var(CASE) {
        ak_common::tls::provider()
            .as_ref()
            .clone()
            .install_default()
            .map_err(|_| eyre::eyre!("crypto provider already set in child"))?;
        return tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()?
            .block_on(async { timeout(Duration::from_secs(20), exercise(&case)).await? });
    }
    for case in ["file", "directory", "both", "invalid", "rotation"] {
        let dir = tempfile::tempdir()?;
        let mut cmd = Command::new(env::current_exe()?);
        cmd.current_dir(dir.path())
            .env("TMPDIR", dir.path())
            .env("NO_PROXY", "127.0.0.1")
            .env("no_proxy", "127.0.0.1")
            .args([
                "--exact",
                "outpost::event::tests::event_trust",
                "--nocapture",
            ])
            .env(CASE, case)
            .env_remove("SSL_CERT_FILE")
            .env_remove("SSL_CERT_DIR");
        if case != "directory" {
            cmd.env("SSL_CERT_FILE", dir.path().join(BUNDLE));
        }
        if matches!(case, "directory" | "both") {
            cmd.env("SSL_CERT_DIR", dir.path().join(DIRECTORY));
        }
        let output = cmd.output()?;
        ensure!(
            output.status.success() && dir.path().join("passed").exists(),
            "trust case {case} failed: {output:?}"
        );
    }
    Ok(())
}

struct Authority {
    pem: String,
    issuer: Issuer<'static, KeyPair>,
}

impl Authority {
    fn new(name: &str) -> Result<Self> {
        let key = KeyPair::generate()?;
        let mut params = CertificateParams::new(Vec::new())?;
        params
            .distinguished_name
            .push(rcgen::DnType::CommonName, name);
        params.is_ca = IsCa::Ca(BasicConstraints::Unconstrained);
        let root = params.self_signed(&key)?;
        Ok(Self {
            pem: pem::encode(&pem::Pem::new("CERTIFICATE", root.der().to_vec())),
            issuer: Issuer::new(params, key),
        })
    }

    fn acceptor(&self, name: &str) -> Result<TlsAcceptor> {
        let key = KeyPair::generate()?;
        let cert = CertificateParams::new(vec![name.to_owned()])?.signed_by(&key, &self.issuer)?;
        let config = ServerConfig::builder_with_provider(ak_common::tls::provider())
            .with_safe_default_protocol_versions()?
            .with_no_client_auth()
            .with_single_cert(
                vec![cert.der().clone()],
                PrivatePkcs8KeyDer::from(key.serialize_der()).into(),
            )?;
        Ok(TlsAcceptor::from(Arc::new(config)))
    }

    async fn handshake(&self, name: &str, insecure: bool) -> Result<()> {
        let acceptor = self.acceptor(name)?;
        let listener = TcpListener::bind("127.0.0.1:0").await?;
        let request = format!("wss://{}/", listener.local_addr()?).into_client_request()?;
        let server = tokio::spawn(async move {
            let (socket, _) = listener.accept().await?;
            let tls = acceptor.accept(socket).await?;
            accept_async(tls).await?;
            Ok::<_, eyre::Report>(())
        });
        let result = connect_events(request, None, insecure).await;
        if result.is_err() {
            server.abort();
        }
        let outcome = server.await;
        drop(result?);
        outcome??;
        Ok(())
    }
}

fn certificate_error(error: &eyre::Report) -> Result<&CertificateError> {
    if let Some(WsError::Io(io)) = error.downcast_ref::<WsError>()
        && let Some(rustls::Error::InvalidCertificate(reason)) =
            io.get_ref().and_then(|e| e.downcast_ref::<rustls::Error>())
    {
        return Ok(reason);
    }
    eyre::bail!("expected a certificate error, got {error:?}")
}

async fn serve_outpost(listener: &TcpListener, acceptor: &TlsAcceptor, name: &str) -> Result<()> {
    use ak_client::models::{Outpost, PaginatedOutpostList};
    use tokio::io::{AsyncBufReadExt as _, AsyncWriteExt as _, BufReader};

    let mut stream = acceptor.accept(listener.accept().await?.0).await?;
    let mut lines = BufReader::new(&mut stream).lines();
    while let Some(line) = lines.next_line().await? {
        if line.is_empty() {
            break;
        }
    }
    let body = serde_json::to_string(&PaginatedOutpostList {
        results: vec![Outpost {
            name: name.into(),
            ..Default::default()
        }],
        ..Default::default()
    })?;
    let response = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: \
         close\r\n\r\n{body}",
        body.len()
    );
    stream.write_all(response.as_bytes()).await?;
    stream.shutdown().await?;
    Ok(())
}

async fn rotation(old: &Authority, new: &Authority, ip: &str) -> Result<()> {
    use ak_client::apis::configuration::Configuration;
    use arc_swap::ArcSwap;

    use crate::outpost::OutpostController;

    fs::write(BUNDLE, &old.pem)?;
    let listener = TcpListener::bind("127.0.0.1:0").await?;
    let api_config = Configuration {
        base_path: format!("https://{}/api/v3", listener.local_addr()?),
        ..Default::default()
    };
    let controller = OutpostController {
        api_config: Arc::new(ArcSwap::from_pointee(api_config)),
        reload_trust: true,
        outpost: ArcSwap::from_pointee(ak_client::models::Outpost::default()),
        instance_uuid: uuid::Uuid::nil(),
        reload_offset: Duration::ZERO,
        m_info: metrics::Gauge::noop(),
        m_last_update: metrics::Gauge::noop(),
        m_connection: metrics::Gauge::noop(),
    };
    let first = old.acceptor(ip)?;
    let second = new.acceptor(ip)?;
    tokio::try_join!(
        controller.refresh(),
        serve_outpost(&listener, &first, "before")
    )?;
    ensure!(controller.outpost.load().name == "before");
    // Switch the server first. Supply the new CA only after the first failed connection.
    let server = async {
        let Err(error) = second.accept(listener.accept().await?.0).await else {
            eyre::bail!("accepted the replacement before its CA was trusted");
        };
        ensure!(
            matches!(
                error
                    .get_ref()
                    .and_then(|e| e.downcast_ref::<rustls::Error>()),
                Some(rustls::Error::AlertReceived(
                    rustls::AlertDescription::UnknownCA
                ))
            ),
            "unexpected client alert: {error:?}"
        );
        fs::write(BUNDLE, &new.pem)?;
        serve_outpost(&listener, &second, "after").await
    };
    tokio::try_join!(controller.refresh(), server)?;
    ensure!(controller.outpost.load().name == "after");
    // Subsequent API calls must use the verified replacement, not the startup client.
    let config = controller.api_config.load_full();
    let request = async {
        let response = config.client.get(&config.base_path).send().await?;
        ensure!(response.status().is_success());
        Ok::<_, eyre::Report>(())
    };
    tokio::try_join!(request, serve_outpost(&listener, &second, "published"))?;
    new.handshake(ip, false).await
}

async fn exercise(case: &str) -> Result<()> {
    let old = Authority::new("Old CA")?;
    let new = Authority::new("New CA")?;
    let ip = "127.0.0.1";
    match case {
        "rotation" => rotation(&old, &new, ip).await?,
        "file" => {
            fs::write(BUNDLE, &old.pem)?;
            old.handshake(ip, false).await?;
            let wrong_name = old
                .handshake("wrong.example", false)
                .await
                .expect_err("TLS verification must fail");
            ensure!(matches!(
                certificate_error(&wrong_name)?,
                CertificateError::NotValidForNameContext { .. }
            ));
            let untrusted = new
                .handshake(ip, false)
                .await
                .expect_err("TLS verification must fail");
            assert_eq!(
                certificate_error(&untrusted)?,
                &CertificateError::UnknownIssuer
            );
            fs::write(BUNDLE, &new.pem)?;
            new.handshake(ip, false).await?;
            let untrusted = old
                .handshake(ip, false)
                .await
                .expect_err("TLS verification must fail");
            assert_eq!(
                certificate_error(&untrusted)?,
                &CertificateError::UnknownIssuer
            );
        }
        "directory" | "both" => {
            fs::create_dir_all(DIRECTORY)?;
            fs::write(std::path::Path::new(DIRECTORY).join("root.pem"), &new.pem)?;
            if case == "both" {
                fs::write(BUNDLE, &old.pem)?;
                old.handshake(ip, false).await?;
            }
            new.handshake(ip, false).await?;
            fs::write(
                std::path::Path::new(DIRECTORY).join("broken.pem"),
                "-----BEGIN CERTIFICATE-----\n!\n-----END CERTIFICATE-----\n",
            )?;
            new.handshake(ip, false).await?;
        }
        "invalid" => {
            let broken = "-----BEGIN CERTIFICATE-----\n!\n-----END CERTIFICATE-----\n";
            for data in [None, Some(""), Some(broken)] {
                if let Some(contents) = data {
                    fs::write(BUNDLE, contents)?;
                }
                let error = old.handshake(ip, false).await.err();
                ensure!(
                    matches!(
                        error
                            .as_ref()
                            .and_then(|e| e.downcast_ref::<rustls::Error>()),
                        Some(rustls::Error::General(_))
                    ),
                    "expected a trust store error before the handshake, got {error:?}"
                );
            }
            old.handshake(ip, true).await?;
            let listener = TcpListener::bind("127.0.0.1:0").await?;
            let request = format!("ws://{}/", listener.local_addr()?).into_client_request()?;
            let server = async {
                accept_async(listener.accept().await?.0).await?;
                Ok::<_, eyre::Report>(())
            };
            drop(tokio::try_join!(
                server,
                connect_events(request, None, false)
            )?);
            let (client, peer) = UnixStream::pair()?;
            let request = "ws://localhost/".into_client_request()?;
            let (accepted, connected) = tokio::join!(
                accept_async(peer),
                connect_events(request, Some(client), false)
            );
            accepted?;
            drop(connected?);
        }
        _ => eyre::bail!("unexpected case"),
    }
    fs::write("passed", "")?;
    Ok(())
}
