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
        rustls::crypto::aws_lc_rs::default_provider()
            .install_default()
            .map_err(|_| eyre::eyre!("crypto provider already set in child"))?;
        return tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()?
            .block_on(async { timeout(Duration::from_secs(20), exercise(&case)).await? });
    }
    for case in ["file", "directory", "both", "invalid"] {
        let dir = tempfile::tempdir()?;
        let mut cmd = Command::new(env::current_exe()?);
        cmd.current_dir(dir.path())
            .args([
                "--exact",
                "outpost::event::tests::event_trust",
                "--nocapture",
            ])
            .env(CASE, case)
            .env_remove("SSL_CERT_FILE")
            .env_remove("SSL_CERT_DIR");
        if case != "directory" {
            cmd.env("SSL_CERT_FILE", BUNDLE);
        }
        if matches!(case, "directory" | "both") {
            cmd.env("SSL_CERT_DIR", DIRECTORY);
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
        params.distinguished_name.push(rcgen::DnType::CommonName, name);
        params.is_ca = IsCa::Ca(BasicConstraints::Unconstrained);
        let root = params.self_signed(&key)?;
        Ok(Self {
            pem: pem::encode(&pem::Pem::new("CERTIFICATE", root.der().to_vec())),
            issuer: Issuer::new(params, key),
        })
    }

    async fn handshake(&self, name: &str, insecure: bool) -> Result<()> {
        let key = KeyPair::generate()?;
        let cert = CertificateParams::new(vec![name.to_owned()])?.signed_by(&key, &self.issuer)?;
        let config = ServerConfig::builder_with_provider(ak_common::tls::provider())
            .with_safe_default_protocol_versions()?
            .with_no_client_auth()
            .with_single_cert(
                vec![cert.der().clone()],
                PrivatePkcs8KeyDer::from(key.serialize_der()).into(),
            )?;
        let acceptor = TlsAcceptor::from(Arc::new(config));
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

async fn exercise(case: &str) -> Result<()> {
    let old = Authority::new("Old CA")?;
    let new = Authority::new("New CA")?;
    let ip = "127.0.0.1";
    match case {
        "file" => {
            fs::write(BUNDLE, &old.pem)?;
            old.handshake(ip, false).await?;
            let wrong_name = old.handshake("wrong.example", false).await.expect_err("TLS verification must fail");
            ensure!(matches!(
                certificate_error(&wrong_name)?,
                CertificateError::NotValidForNameContext { .. }
            ));
            let untrusted = new.handshake(ip, false).await.expect_err("TLS verification must fail");
            assert_eq!(certificate_error(&untrusted)?, &CertificateError::UnknownIssuer);
            fs::write(BUNDLE, &new.pem)?;
            new.handshake(ip, false).await?;
            let untrusted = old.handshake(ip, false).await.expect_err("TLS verification must fail");
            assert_eq!(certificate_error(&untrusted)?, &CertificateError::UnknownIssuer);
        }
        "directory" | "both" => {
            fs::create_dir_all(DIRECTORY)?;
            fs::write("certs/root.pem", &new.pem)?;
            if case == "both" {
                fs::write(BUNDLE, &old.pem)?;
                old.handshake(ip, false).await?;
            }
            new.handshake(ip, false).await?;
            fs::write(
                "certs/broken.pem",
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
