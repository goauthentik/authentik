//! Realm configuration received from authentik.
//!
//! Everything is validated here, before it gets anywhere near a config file. authentik already
//! validates the same things; this is the outpost's own line of defense.

use ak_client::models::KerberosOutpostConfig;
use eyre::{Result, eyre};

/// The only enctypes the KDC may use, RFC 8009 AES-SHA2.
///
/// Must match `KERBEROS_ENCTYPES` in `authentik/enterprise/providers/kerberos/models.py`.
pub(crate) const ENCTYPES: [&str; 2] = ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"];
/// Enctype of the realm master key.
pub(crate) const MASTER_KEY_TYPE: &str = "aes256-cts-hmac-sha384-192";

const REALM_MAX_LENGTH: usize = 253;

/// A validated realm configuration, ready to render.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct RealmConfig {
    pub(crate) realm: String,
    /// Maximum ticket lifetime, in seconds.
    pub(crate) max_life: u64,
    /// Maximum renewable ticket lifetime, in seconds.
    pub(crate) max_renewable_life: u64,
}

impl RealmConfig {
    pub(crate) fn new(realm: String, max_life: u64, max_renewable_life: u64) -> Result<Self> {
        validate_realm(&realm)?;
        if max_life == 0 {
            return Err(eyre!("maximum ticket lifetime must be longer than zero"));
        }
        if max_renewable_life < max_life {
            return Err(eyre!(
                "maximum renewable lifetime must be at least the maximum ticket lifetime"
            ));
        }
        Ok(Self {
            realm,
            max_life,
            max_renewable_life,
        })
    }
}

impl TryFrom<KerberosOutpostConfig> for RealmConfig {
    type Error = eyre::Report;

    fn try_from(config: KerberosOutpostConfig) -> Result<Self> {
        if !config.enctypes.iter().map(String::as_str).eq(ENCTYPES) {
            return Err(eyre!(
                "refusing realm configuration with enctypes {:?}, only {:?} are allowed",
                config.enctypes,
                ENCTYPES,
            ));
        }
        if config.master_key_type != MASTER_KEY_TYPE {
            return Err(eyre!(
                "refusing realm configuration with master key type {:?}, only {MASTER_KEY_TYPE:?} \
                 is allowed",
                config.master_key_type,
            ));
        }
        Self::new(
            config.realm,
            u64::from(config.max_ticket_lifetime),
            u64::from(config.max_renewable_lifetime),
        )
    }
}

/// Check that a realm is upper-case letters, digits and hyphens, in labels separated by single
/// dots. Anything else could break out of the generated config.
pub(crate) fn validate_realm(realm: &str) -> Result<()> {
    let invalid = || eyre!("invalid realm {realm:?}");
    if realm.is_empty() || realm.len() > REALM_MAX_LENGTH {
        return Err(invalid());
    }
    for label in realm.split('.') {
        if label.is_empty() || label.starts_with('-') || label.ends_with('-') {
            return Err(invalid());
        }
        if !label
            .bytes()
            .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b'-')
        {
            return Err(invalid());
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use ak_client::models::KerberosOutpostConfig;

    use super::{ENCTYPES, MASTER_KEY_TYPE, RealmConfig, validate_realm};

    fn api_config() -> KerberosOutpostConfig {
        KerberosOutpostConfig {
            pk: 1,
            name: "realm".to_owned(),
            realm: "EXAMPLE.COM".to_owned(),
            max_ticket_lifetime: 36000,
            max_renewable_lifetime: 604_800,
            enctypes: ENCTYPES.iter().map(|e| (*e).to_owned()).collect(),
            master_key_type: MASTER_KEY_TYPE.to_owned(),
        }
    }

    #[test]
    fn from_api() {
        let config = RealmConfig::try_from(api_config()).expect("valid config");
        assert_eq!(
            config,
            RealmConfig {
                realm: "EXAMPLE.COM".to_owned(),
                max_life: 36000,
                max_renewable_life: 604_800,
            }
        );
    }

    #[test]
    fn refuses_other_enctypes() {
        for enctypes in [
            vec!["rc4-hmac"],
            vec!["aes256-cts-hmac-sha1-96"],
            vec!["aes128-cts-hmac-sha1-96"],
            vec!["des3-cbc-sha1"],
            vec!["camellia256-cts-cmac"],
            vec!["aes256-cts-hmac-sha384-192"],
            vec![
                "aes256-cts-hmac-sha384-192",
                "aes128-cts-hmac-sha256-128",
                "rc4-hmac",
            ],
            vec!["aes128-cts-hmac-sha256-128", "aes256-cts-hmac-sha384-192"],
            vec![],
        ] {
            let mut config = api_config();
            config.enctypes = enctypes.iter().map(|e| (*e).to_owned()).collect();
            let _err = RealmConfig::try_from(config).expect_err(&format!("accepted {enctypes:?}"));
        }
    }

    #[test]
    fn refuses_other_master_key_type() {
        for master_key_type in ["aes256-cts-hmac-sha1-96", "des3-cbc-sha1", "rc4-hmac", ""] {
            let mut config = api_config();
            config.master_key_type = master_key_type.to_owned();
            let _err = RealmConfig::try_from(config).expect_err(master_key_type);
        }
    }

    #[test]
    fn refuses_bad_lifetimes() {
        let mut config = api_config();
        config.max_ticket_lifetime = 0_u32;
        let _err = RealmConfig::try_from(config).expect_err("zero lifetime");

        let mut config = api_config();
        config.max_renewable_lifetime = 10_u32;
        let _err = RealmConfig::try_from(config).expect_err("renewable shorter than ticket");
    }

    #[test]
    fn realms() {
        for realm in ["EXAMPLE.COM", "A-B.C1", "LOCAL", "X", "1.2.3"] {
            validate_realm(realm).expect(realm);
        }
        for realm in [
            "",
            "example.com",
            "EXAMPLE COM",
            ".EXAMPLE.COM",
            "EXAMPLE.COM.",
            "EXAMPLE..COM",
            "-EXAMPLE.COM",
            "EXAMPLE-.COM",
            "EXAMPLE_COM",
            "EXAMPLE.COM}",
            "EXAMPLE.COM\n}",
            "EXAMPLE.COM\nkdc_ports = 1",
            "EXAMPLE/COM",
            "../ETC",
            "\u{c4}.COM",
            &"A".repeat(254),
        ] {
            let _err = validate_realm(realm).expect_err(realm);
        }
    }
}
