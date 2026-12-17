//! Writing the config files and creating the realm's principal database.
//!
//! The database and its stash file live on the outpost's persistent volume. The stash holds the
//! master key, which decrypts every key in the realm, so permissions are kept tight: the realm
//! directory is `0700` and every file in it `0600`. They're re-applied on every start, since
//! volumes can be restored or mounted with looser permissions.

use std::{fmt::Write as _, os::unix::fs::PermissionsExt as _, path::Path, process::Stdio};

use eyre::{Result, WrapErr as _, eyre};
use tokio::{
    fs,
    io::AsyncWriteExt as _,
    process::Command,
    time::{Duration, timeout},
};
use tracing::{info, warn};

use super::{
    Paths,
    config::{RealmConfig, validate_realm},
    render::Rendered,
};

const DIR_MODE: u32 = 0o700;
const FILE_MODE: u32 = 0o600;
/// How long `kdb5_util create` may take before the outpost gives up on it. Without a bound,
/// a `kdb5_util` that hangs would wedge the outpost forever.
const CREATE_TIMEOUT: Duration = Duration::from_secs(60);

async fn create_private_dir(path: &Path) -> Result<()> {
    fs::DirBuilder::new()
        .recursive(true)
        .mode(DIR_MODE)
        .create(path)
        .await
        .wrap_err_with(|| format!("failed to create {}", path.display()))?;
    fs::set_permissions(path, std::fs::Permissions::from_mode(DIR_MODE)).await?;
    Ok(())
}

async fn write_private_file(path: &Path, contents: &str) -> Result<()> {
    if let Some(parent) = path.parent() {
        create_private_dir(parent).await?;
    }
    fs::write(path, contents)
        .await
        .wrap_err_with(|| format!("failed to write {}", path.display()))?;
    fs::set_permissions(path, std::fs::Permissions::from_mode(FILE_MODE)).await?;
    Ok(())
}

/// Write the rendered `kdc.conf` and `krb5.conf`.
pub(crate) async fn write_config(rendered: &Rendered, paths: &Paths) -> Result<()> {
    write_private_file(&paths.kdc_profile, &rendered.kdc_conf).await?;
    write_private_file(&paths.krb5_config, &rendered.krb5_conf).await?;
    Ok(())
}

fn generate_master_password() -> String {
    let bytes: [u8; 32] = rand::random();
    bytes
        .iter()
        .fold(String::with_capacity(64), |mut out, byte| {
            let _ = write!(out, "{byte:02x}");
            out
        })
}

/// Create the realm's principal database and stash file, unless they already exist.
///
/// Returns whether a new database was created. Expects the config files to be written already.
/// `create_timeout` bounds how long `kdb5_util create` may run.
pub(crate) async fn ensure_database(
    config: &RealmConfig,
    paths: &Paths,
    create_timeout: Duration,
) -> Result<bool> {
    let realm_dir = paths.realm_dir(&config.realm);
    let principal = paths.principal_database(&config.realm);
    let stash = paths.stash(&config.realm);
    create_private_dir(&realm_dir).await?;

    let has_principal = fs::try_exists(&principal).await?;
    let has_stash = fs::try_exists(&stash).await?;
    match (has_principal, has_stash) {
        (true, true) => return Ok(false),
        (true, false) => {
            return Err(eyre!(
                "the principal database {} exists but its stash file {} is missing. If this \
                 realm was just created and has no principals yet, remove the database files \
                 in {} and restart. If it already had principals, restore the stash file from \
                 a backup: the master password is discarded by design, so the stash file \
                 cannot be recreated",
                principal.display(),
                stash.display(),
                realm_dir.display(),
            ));
        }
        (false, true) => {
            return Err(eyre!(
                "the stash file {} exists but the principal database {} is missing; restore the \
                 database from a backup, or remove the stash file to create an empty realm",
                stash.display(),
                principal.display(),
            ));
        }
        (false, false) => {
            let unexpected = unexpected_realm_dirs(&paths.data_dir, &config.realm).await;
            if !unexpected.is_empty() {
                warn!(
                    realms = %unexpected.join(", "),
                    "the data volume {} holds directories for other realms; if that is stale \
                     key material, remove or migrate it deliberately",
                    paths.data_dir.display()
                );
            }
        }
    }

    info!(realm = config.realm, "creating principal database");
    // The master password is only needed to derive the master key, which kdb5_util writes to
    // the stash file. It's passed on stdin so it never shows up in the process list, and it's
    // never logged or stored.
    let password = generate_master_password();
    let mut child = Command::new(&paths.kdb5_util)
        .args(["-r", &config.realm, "create", "-s"])
        .env("KRB5_CONFIG", &paths.krb5_config)
        .env("KRB5_KDC_PROFILE", &paths.kdc_profile)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true)
        .spawn()
        .wrap_err_with(|| format!("failed to run {}", paths.kdb5_util.display()))?;
    if let Some(mut stdin) = child.stdin.take() {
        stdin
            .write_all(format!("{password}\n{password}\n").as_bytes())
            .await?;
    }
    // The timeout drops the future, and with it the child: kill_on_drop kills kdb5_util
    let output = match timeout(create_timeout, child.wait_with_output()).await {
        Ok(output) => output?,
        Err(_) => {
            return Err(eyre!(
                "kdb5_util create timed out after {}s and was killed; the principal database \
                 may be incomplete",
                create_timeout.as_secs()
            ));
        }
    };
    let redact = |bytes: &[u8]| String::from_utf8_lossy(bytes).replace(&password, "<redacted>");
    let stdout = redact(&output.stdout);
    let stderr = redact(&output.stderr);
    if !output.status.success() {
        return Err(eyre!(
            "kdb5_util create failed with {}: {}{}",
            output.status,
            stdout.trim(),
            stderr.trim()
        ));
    }
    info!(realm = config.realm, "created principal database");
    Ok(true)
}

/// Set the realm directory to `0700` and every file in it to `0600`.
pub(crate) async fn tighten_permissions(config: &RealmConfig, paths: &Paths) -> Result<()> {
    let realm_dir = paths.realm_dir(&config.realm);
    fs::set_permissions(&realm_dir, std::fs::Permissions::from_mode(DIR_MODE)).await?;
    let mut entries = fs::read_dir(&realm_dir).await?;
    while let Some(entry) = entries.next_entry().await? {
        let file_type = entry.file_type().await?;
        if file_type.is_dir() || file_type.is_symlink() {
            warn!(path = %entry.path().display(), "unexpected entry in realm directory");
            continue;
        }
        let mode = entry.metadata().await?.permissions().mode() & 0o7777;
        if mode != FILE_MODE {
            fs::set_permissions(entry.path(), std::fs::Permissions::from_mode(FILE_MODE)).await?;
        }
    }
    Ok(())
}

/// Write the config, create the database if needed, and tighten permissions.
pub(crate) async fn prepare(config: &RealmConfig, paths: &Paths) -> Result<()> {
    let rendered = super::render::render(config, paths)?;
    write_config(&rendered, paths).await?;
    ensure_database(config, paths, CREATE_TIMEOUT).await?;
    tighten_permissions(config, paths).await?;
    Ok(())
}

/// Realm-like directories in the data volume, other than the configured realm's, that hold
/// data.
///
/// Realm data is keyed off `<data_dir>/<REALM>`. If the outpost is ever pointed at a different
/// realm, the old realm's key material stays on the volume; warn about these directories so it
/// isn't left at rest unnoticed. Nothing is ever deleted.
async fn unexpected_realm_dirs(data_dir: &Path, realm: &str) -> Vec<String> {
    let mut found = Vec::new();
    let Ok(mut entries) = fs::read_dir(data_dir).await else {
        return found;
    };
    while let Ok(Some(entry)) = entries.next_entry().await {
        let Ok(file_type) = entry.file_type().await else {
            continue;
        };
        // Like tighten_permissions: skip symlinks and anything that isn't a directory
        if !file_type.is_dir() || file_type.is_symlink() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().into_owned();
        if name == realm || validate_realm(&name).is_err() {
            continue;
        }
        let has_data = match fs::read_dir(entry.path()).await {
            Ok(mut sub) => sub.next_entry().await.ok().flatten().is_some(),
            Err(_) => false,
        };
        if has_data {
            found.push(name);
        }
    }
    found.sort();
    found
}

#[cfg(test)]
pub(crate) mod tests {
    use std::{
        os::unix::fs::PermissionsExt as _,
        path::{Path, PathBuf},
    };

    use tempfile::TempDir;
    use tokio::time::{Duration, Instant, sleep};

    use super::{ensure_database, generate_master_password, prepare, unexpected_realm_dirs};
    use crate::outpost::kerberos::{Paths, config::RealmConfig};

    pub(crate) fn write_script(dir: &Path, name: &str, body: &str) -> PathBuf {
        let path = dir.join(name);
        std::fs::write(&path, format!("#!/bin/sh\n{body}\n")).expect("write script");
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o755))
            .expect("chmod script");
        path
    }

    /// A fake `kdb5_util` that records its arguments and stdin, and creates the database files
    /// with loose permissions, like a careless umask would.
    pub(crate) fn fake_kdb5_util(dir: &Path) -> PathBuf {
        let log = dir.join("kdb5_util.log");
        let data = dir.join("data");
        write_script(
            dir,
            "kdb5_util",
            &format!(
                "echo \"args: $*\" >> {log}\necho \"KRB5_KDC_PROFILE=$KRB5_KDC_PROFILE\" >> \
                 {log}\nhead -c 200 > {stdin}\nrealm=\"$2\"\ntouch {data}/$realm/principal \
                 {data}/$realm/principal.kadm5 {data}/$realm/principal.ok \
                 {data}/$realm/stash\nchmod 0644 {data}/$realm/principal \
                 {data}/$realm/principal.kadm5 {data}/$realm/principal.ok \
                 {data}/$realm/stash\nchmod 0755 {data}/$realm\necho 'Initializing database for \
                 realm'",
                log = log.display(),
                stdin = dir.join("kdb5_util.stdin").display(),
                data = data.display(),
            ),
        )
    }

    pub(crate) fn test_paths(dir: &Path) -> Paths {
        let kdcpolicy_plugin = dir.join("authentik.so");
        std::fs::write(&kdcpolicy_plugin, "").expect("write plugin");
        Paths {
            data_dir: dir.join("data"),
            krb5_config: dir.join("run/krb5.conf"),
            kdc_profile: dir.join("run/kdc.conf"),
            krb5kdc: dir.join("krb5kdc"),
            kdb5_util: fake_kdb5_util(dir),
            kdcpolicy_plugin,
            kdcpolicy_socket: dir.join("run/kdcpolicy.sock"),
        }
    }

    fn mode(path: &Path) -> u32 {
        std::fs::metadata(path)
            .expect("metadata")
            .permissions()
            .mode()
            & 0o7777
    }

    fn config() -> RealmConfig {
        RealmConfig::new("EXAMPLE.COM".to_owned(), 36000, 604_800).expect("valid config")
    }

    #[tokio::test]
    async fn creates_database_once_and_tightens_modes() {
        let dir = TempDir::new().expect("tempdir");
        let paths = test_paths(dir.path());
        let config = config();

        prepare(&config, &paths).await.expect("prepare");

        let log = std::fs::read_to_string(dir.path().join("kdb5_util.log")).expect("log");
        assert_eq!(log.matches("args: -r EXAMPLE.COM create -s").count(), 1);
        assert!(log.contains(&format!("KRB5_KDC_PROFILE={}", paths.kdc_profile.display())));
        // The password went to stdin twice (entry and confirmation), not to the arguments
        let stdin = std::fs::read_to_string(dir.path().join("kdb5_util.stdin")).expect("stdin");
        let lines: Vec<&str> = stdin.lines().collect();
        assert_eq!(lines.len(), 2);
        assert_eq!(lines.first(), lines.get(1));
        let password = lines.first().expect("password");
        assert_eq!(password.len(), 64);
        assert!(!log.contains(password));

        let realm_dir = paths.realm_dir("EXAMPLE.COM");
        assert_eq!(mode(&realm_dir), 0o700);
        for file in ["principal", "principal.kadm5", "principal.ok", "stash"] {
            assert_eq!(mode(&realm_dir.join(file)), 0o600, "{file}");
        }
        assert_eq!(mode(&paths.kdc_profile), 0o600);
        assert_eq!(mode(&paths.krb5_config), 0o600);

        // Loosen everything again, as a restored volume might be, and start again
        std::fs::set_permissions(&realm_dir, std::fs::Permissions::from_mode(0o777))
            .expect("chmod");
        std::fs::set_permissions(
            realm_dir.join("stash"),
            std::fs::Permissions::from_mode(0o644),
        )
        .expect("chmod");
        prepare(&config, &paths).await.expect("prepare again");
        let log = std::fs::read_to_string(dir.path().join("kdb5_util.log")).expect("log");
        assert_eq!(
            log.matches("create -s").count(),
            1,
            "database created twice"
        );
        assert_eq!(mode(&realm_dir), 0o700);
        assert_eq!(mode(&realm_dir.join("stash")), 0o600);
    }

    #[tokio::test]
    async fn missing_stash_is_an_error() {
        let dir = TempDir::new().expect("tempdir");
        let paths = test_paths(dir.path());
        let config = config();
        prepare(&config, &paths).await.expect("prepare");
        std::fs::remove_file(paths.stash("EXAMPLE.COM")).expect("remove stash");
        let err = prepare(&config, &paths)
            .await
            .expect_err("started without stash")
            .to_string();
        assert!(err.contains("stash file"), "{err}");
        // Both ways out: a realm that was just created removes the partial database, an
        // established one restores the stash from a backup
        assert!(err.contains("remove the database files"), "{err}");
        assert!(
            err.contains("restore the stash file from a backup"),
            "{err}"
        );
    }

    #[tokio::test]
    async fn missing_database_with_stash_is_an_error() {
        let dir = TempDir::new().expect("tempdir");
        let paths = test_paths(dir.path());
        let config = config();
        prepare(&config, &paths).await.expect("prepare");
        std::fs::remove_file(paths.principal_database("EXAMPLE.COM")).expect("remove database");
        let _err = prepare(&config, &paths)
            .await
            .expect_err("recreated a database over an existing stash");
    }

    #[tokio::test]
    async fn failed_create_is_an_error_without_the_password() {
        let dir = TempDir::new().expect("tempdir");
        let mut paths = test_paths(dir.path());
        // Echo stdin, which holds the master password, back on stderr and fail
        paths.kdb5_util = write_script(
            dir.path(),
            "kdb5_util_fail",
            "cat >&2
exit 3",
        );
        let err = prepare(&config(), &paths)
            .await
            .expect_err("ignored failure")
            .to_string();
        assert!(err.contains("kdb5_util create failed"), "{err}");
        assert!(err.contains("<redacted>"), "{err}");
        assert!(
            !err.bytes()
                .collect::<Vec<_>>()
                .windows(64)
                .any(|w| w.iter().all(u8::is_ascii_hexdigit)),
            "password leaked into the error: {err}"
        );
    }

    #[test]
    fn master_password() {
        let first = generate_master_password();
        assert_eq!(first.len(), 64);
        assert!(first.bytes().all(|b| b.is_ascii_hexdigit()));
        assert_ne!(first, generate_master_password());
    }

    /// Whether `pid` refers to a running process. A killed child counts as stopped even while
    /// it lingers as a zombie, since it can't be reaped until its parent waits for it.
    fn process_running(pid: u32) -> bool {
        let Ok(output) = std::process::Command::new("ps")
            .args(["-p", &pid.to_string(), "-o", "state="])
            .output()
        else {
            return false;
        };
        let state = String::from_utf8_lossy(&output.stdout);
        let state = state.trim();
        !state.is_empty() && !state.starts_with('Z')
    }

    /// Wait until `pid` is no longer running, giving up after ten seconds.
    pub(crate) async fn wait_until_stopped(pid: u32) {
        let deadline = Instant::now() + Duration::from_secs(10);
        while process_running(pid) {
            assert!(Instant::now() < deadline, "process {pid} is still running");
            sleep(Duration::from_millis(20)).await;
        }
    }

    #[tokio::test]
    async fn create_timeout_kills_kdb5_util() {
        let dir = TempDir::new().expect("tempdir");
        let mut paths = test_paths(dir.path());
        // A kdb5_util that never finishes; the exec keeps the script's pid, so killing it
        // kills the only process
        let pid_file = dir.path().join("kdb5_util.pid");
        paths.kdb5_util = write_script(
            dir.path(),
            "kdb5_util_slow",
            &format!("echo $$ > {}\nexec sleep 30", pid_file.display()),
        );

        let err = ensure_database(&config(), &paths, Duration::from_millis(200))
            .await
            .expect_err("kdb5_util that never finishes");
        assert!(err.to_string().contains("timed out"), "{err}");

        let pid = std::fs::read_to_string(&pid_file)
            .expect("pid file")
            .trim()
            .parse()
            .expect("pid");
        wait_until_stopped(pid).await;
    }

    #[tokio::test]
    async fn unexpected_realm_dirs_are_reported() {
        let dir = TempDir::new().expect("tempdir");
        let data = dir.path().join("data");
        // The configured realm's own directory
        std::fs::create_dir_all(data.join("EXAMPLE.COM")).expect("mkdir");
        std::fs::write(data.join("EXAMPLE.COM/principal"), "").expect("write");
        // Realms with data that aren't the configured one
        std::fs::create_dir_all(data.join("OLD.REALM")).expect("mkdir");
        std::fs::write(data.join("OLD.REALM/stash"), "").expect("write");
        std::fs::create_dir_all(data.join("NEW.REALM")).expect("mkdir");
        std::fs::write(data.join("NEW.REALM/principal"), "").expect("write");
        // Not stale key material: empty, not realm-like, a symlink, or a plain file
        std::fs::create_dir_all(data.join("EMPTY.REALM")).expect("mkdir");
        std::fs::create_dir_all(data.join("lost+found")).expect("mkdir");
        std::fs::write(data.join("lost+found/keep"), "").expect("write");
        std::os::unix::fs::symlink(data.join("OLD.REALM"), data.join("LINK.REALM"))
            .expect("symlink");
        std::fs::write(data.join("notes.txt"), "").expect("write");

        assert_eq!(
            unexpected_realm_dirs(&data, "EXAMPLE.COM").await,
            ["NEW.REALM", "OLD.REALM"]
        );
    }
}
