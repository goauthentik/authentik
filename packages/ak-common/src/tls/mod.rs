//! TLS utilities
use std::sync::Arc;

use eyre::{Result, eyre};
use rustls::{
    crypto::{CryptoProvider, aws_lc_rs},
    server::ResolvesServerCert,
};
use tracing::trace;

use crate::config;

pub mod client;
pub mod self_signed;
pub mod store;

/// Dummy resolver for FIPS compliance check.
#[derive(Debug)]
struct EmptyCertResolver;

#[expect(
    clippy::missing_trait_methods,
    reason = "this is just a dummy implementation to check FIPS compliance"
)]
impl ResolvesServerCert for EmptyCertResolver {
    fn resolve(
        &self,
        _client_hello: rustls::server::ClientHello<'_>,
    ) -> Option<Arc<rustls::sign::CertifiedKey>> {
        None
    }
}

/// The process-wide crypto provider installed by [`init`], falling back to `aws-lc-rs`.
pub fn provider() -> Arc<CryptoProvider> {
    CryptoProvider::get_default()
        .cloned()
        .unwrap_or_else(|| Arc::new(aws_lc_rs::default_provider()))
}

/// Check if fips is enabled.
fn is_fips_enabled() -> bool {
    let client_fips = rustls::ClientConfig::builder_with_provider(provider())
        .with_safe_default_protocol_versions()
        .is_ok_and(|builder| {
            builder
                .with_root_certificates(rustls::RootCertStore::empty())
                .with_no_client_auth()
                .fips()
        });
    let server_fips = rustls::ServerConfig::builder_with_provider(provider())
        .with_safe_default_protocol_versions()
        .is_ok_and(|builder| {
            builder
                .with_no_client_auth()
                .with_cert_resolver(Arc::new(EmptyCertResolver {}))
                .fips()
        });
    client_fips && server_fips
}

/// Initialize default [`rustls`] crypto provider, and check that FIPS is working correctly.
pub fn init() -> Result<()> {
    trace!("installing rustls crypto provider");
    #[expect(
        clippy::unwrap_in_result,
        reason = "result type does not implement Error"
    )]
    aws_lc_rs::default_provider()
        .install_default()
        .expect("Failed to install rustls provider");

    if config::get().compliance.fips.enabled && !is_fips_enabled() {
        return Err(eyre!("A non fips crypto provider was installed"));
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn init() {
        crate::config::init().expect("failed to initialize config");

        super::init().expect("failed to initialized rustls");
        assert!(super::is_fips_enabled());
    }
}
