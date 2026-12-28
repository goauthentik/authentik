//! Filesystem-backed session store: one JSON file per session.

use std::{
    fs::{File, TryLockError},
    io::{ErrorKind, Write as _},
    os::unix::fs::OpenOptionsExt as _,
    path::{Path, PathBuf},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use ak_common::Arbiter;
use eyre::Result;
use serde::{Deserialize, Serialize};
use tokio::{sync::oneshot, task::spawn_blocking, time::interval};
use tracing::{debug, warn};
use uuid::Uuid;

use crate::outpost::proxy::{claims::Claims, session::SessionData};

/// How often expired session files are swept from disk.
const CLEANUP_INTERVAL: Duration = Duration::from_mins(5);

const SESSION_FILE_PREFIX: &str = "session_";

/// Temporary files older than this belong to a save that did not finish.
const TMP_FILE_MAX_AGE: Duration = Duration::from_hours(1);

/// Lock file ensuring a single process sweeps a shared session directory at once.
const CLEANUP_LOCK_FILE: &str = "session-cleanup.lock";

/// Session files hold the user's claims and raw token, so restrict them to the
/// owner.
const SESSION_FILE_MODE: u32 = 0o600;

#[derive(Debug, Clone)]
pub(crate) struct FsSessionStore {
    dir: PathBuf,
}

#[derive(Serialize, Deserialize)]
struct StoredSession {
    expires: i64,
    data: SessionData,
}

fn now_unix() -> i64 {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs());
    i64::try_from(secs).unwrap_or(i64::MAX)
}

/// Create `path` exclusively with owner-only permissions. The lock tells the
/// cleanup that the file is in use, for as long as the returned file is open.
fn create_tmp(path: &Path) -> std::io::Result<File> {
    let file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(SESSION_FILE_MODE)
        .open(path)?;
    // The cleanup is removing the file. Ignore other errors: without lock support,
    // the cleanup does not remove temporary files.
    if matches!(file.try_lock(), Err(TryLockError::WouldBlock)) {
        return Err(ErrorKind::WouldBlock.into());
    }
    Ok(file)
}

/// Remove the temporary file at `path` if its save did not finish, for example
/// because the process was killed.
fn remove_abandoned_tmp(path: &Path) -> std::io::Result<()> {
    // Do not follow a link or wait for a pipe: the directory is shared.
    let file = std::fs::OpenOptions::new()
        .write(true)
        .custom_flags(nix::libc::O_NOFOLLOW | nix::libc::O_NONBLOCK)
        .open(path)?;
    let meta = file.metadata()?;
    let is_old = meta
        .modified()?
        .elapsed()
        .is_ok_and(|age| age > TMP_FILE_MAX_AGE);
    // A running save holds the lock. Keep the lock until the file is removed.
    if meta.is_file() && is_old && file.try_lock().is_ok() {
        std::fs::remove_file(path)?;
    }
    Ok(())
}

/// Atomically write `json` to `target` with owner-only permissions: stage it in
/// `tmp` then rename over `target`. The rename is atomic, so concurrent readers
/// never observe a partial write. The caller removes `tmp` if this returns an
/// error. `request` is closed when the request is cancelled.
fn write_atomic(
    tmp: &Path,
    target: &Path,
    json: &[u8],
    request: &oneshot::Sender<()>,
) -> std::io::Result<()> {
    // Keep the file open, and so locked, until after the rename.
    let mut file = create_tmp(tmp)?;
    file.write_all(json)?;
    // A cancelled save must not replace the result of a later one.
    if request.is_closed() {
        return Err(ErrorKind::Interrupted.into());
    }
    std::fs::rename(tmp, target)
}

impl FsSessionStore {
    /// Create a store, verifying the directory is writable.
    pub(crate) fn new(dir: PathBuf) -> Result<Self> {
        let probe = dir.join(format!("{SESSION_FILE_PREFIX}write_test"));
        std::fs::OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .mode(SESSION_FILE_MODE)
            .open(&probe)?;
        let _ = std::fs::remove_file(&probe);
        Ok(Self { dir })
    }

    fn path(&self, sid: &str) -> PathBuf {
        self.dir.join(format!("{SESSION_FILE_PREFIX}{sid}"))
    }

    /// A unique temporary path used to stage an atomic write. The leading dot
    /// keeps it out of the `session_` namespace scanned by logout.
    fn tmp_path(&self, sid: &str) -> PathBuf {
        self.dir.join(format!(
            ".{SESSION_FILE_PREFIX}{sid}.{}.tmp",
            Uuid::new_v4()
        ))
    }

    pub(crate) async fn load(&self, sid: &str) -> Result<Option<SessionData>> {
        let path = self.path(sid);
        let bytes = match tokio::fs::read(&path).await {
            Ok(bytes) => bytes,
            Err(err) if err.kind() == ErrorKind::NotFound => return Ok(None),
            Err(err) => return Err(err.into()),
        };
        // Unreadable data (e.g. a session written by the old Go proxy) is treated
        // as absent and removed, so the user simply re-authenticates.
        let Ok(record) = serde_json::from_slice::<StoredSession>(&bytes) else {
            let _ = tokio::fs::remove_file(&path).await;
            return Ok(None);
        };
        if record.expires <= now_unix() {
            let _ = tokio::fs::remove_file(&path).await;
            return Ok(None);
        }
        Ok(Some(record.data))
    }

    pub(crate) async fn save(
        &self,
        sid: &str,
        data: &SessionData,
        max_age: Duration,
    ) -> Result<()> {
        let ttl = i64::try_from(max_age.as_secs()).unwrap_or(i64::MAX);
        let record = StoredSession {
            expires: now_unix().saturating_add(ttl),
            data: data.clone(),
        };
        let json = serde_json::to_vec(&record)?;

        let tmp = self.tmp_path(sid);
        let target = self.path(sid);
        // Once started, a blocking task runs to its end even if the request is
        // cancelled, so it does not leave `tmp` behind. Cancellation drops
        // `_receiver`, which closes `request`.
        let (request, _receiver) = oneshot::channel();
        spawn_blocking(move || {
            write_atomic(&tmp, &target, &json, &request).inspect_err(|_| {
                let _ = std::fs::remove_file(&tmp);
            })
        })
        .await??;
        Ok(())
    }

    pub(crate) async fn logout(
        &self,
        filter: &(dyn Fn(&Claims) -> bool + Send + Sync),
    ) -> Result<()> {
        let mut entries = tokio::fs::read_dir(&self.dir).await?;
        while let Some(entry) = entries.next_entry().await? {
            let name = entry.file_name();
            let Some(name) = name.to_str() else {
                continue;
            };
            if !name.starts_with(SESSION_FILE_PREFIX) {
                continue;
            }
            let path = entry.path();
            let Ok(bytes) = tokio::fs::read(&path).await else {
                continue;
            };
            let Ok(record) = serde_json::from_slice::<StoredSession>(&bytes) else {
                continue;
            };
            if let Some(claims) = &record.data.claims
                && filter(claims)
            {
                let _ = tokio::fs::remove_file(&path).await;
            }
        }
        Ok(())
    }

    /// Whether `name` has the exact form that `tmp_path` creates. The directory is
    /// shared, so other files must stay in place.
    fn is_tmp_name(name: &str) -> bool {
        let is_uuid = |id: &str| Uuid::parse_str(id).is_ok_and(|uuid| uuid.to_string() == id);
        name.strip_prefix('.')
            .and_then(|name| name.strip_prefix(SESSION_FILE_PREFIX))
            .and_then(|name| name.strip_suffix(".tmp"))
            .and_then(|name| name.split_once('.'))
            .is_some_and(|(sid, id)| is_uuid(sid) && is_uuid(id))
    }

    /// Remove expired session files and abandoned temporary files from the store
    /// directory.
    pub(crate) async fn cleanup(&self) -> Result<()> {
        // Hold an advisory `flock` so that, when several processes share a
        // session directory, only one sweeps at a time. `lock` is kept in scope
        // for the whole sweep and releases when dropped. The lock lives on the
        // kernel's open file description, so a crash releases it automatically;
        // the leftover lock file is harmless and reused on the next run (do NOT
        // delete it as "stale" — that would defeat the locking).
        let lock = File::create(self.dir.join(CLEANUP_LOCK_FILE))?;
        match lock.try_lock() {
            Ok(()) => {}
            Err(TryLockError::WouldBlock) => {
                debug!("session cleanup already running elsewhere, skipping");
                return Ok(());
            }
            Err(TryLockError::Error(err)) => return Err(err.into()),
        }

        let now = now_unix();
        let mut entries = tokio::fs::read_dir(&self.dir).await?;
        while let Some(entry) = entries.next_entry().await? {
            let name = entry.file_name();
            let Some(name) = name.to_str() else {
                continue;
            };
            if Self::is_tmp_name(name) {
                let path = entry.path();
                let _ = spawn_blocking(move || remove_abandoned_tmp(&path)).await;
                continue;
            }
            if !name.starts_with(SESSION_FILE_PREFIX) {
                continue;
            }
            let path = entry.path();
            let Ok(bytes) = tokio::fs::read(&path).await else {
                continue;
            };
            if let Ok(record) = serde_json::from_slice::<StoredSession>(&bytes)
                && record.expires <= now
            {
                let _ = tokio::fs::remove_file(&path).await;
            }
        }
        Ok(())
    }
}

/// Periodically sweep expired session files from the system temp dir until shutdown.
pub(crate) async fn cleanup_loop(arbiter: Arbiter) -> Result<()> {
    let store = match FsSessionStore::new(std::env::temp_dir()) {
        Ok(store) => store,
        Err(err) => {
            warn!(?err, "session directory not writable; cleanup disabled");
            return Ok(());
        }
    };
    let mut ticker = interval(CLEANUP_INTERVAL);
    loop {
        tokio::select! {
            _ = ticker.tick() => {
                if let Err(err) = store.cleanup().await {
                    warn!(?err, "session cleanup failed");
                }
            }
            () = arbiter.shutdown() => break,
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::{ffi::OsString, io::ErrorKind, time::Duration};

    use futures::FutureExt as _;
    use tempfile::{TempDir, tempdir};
    use tokio::task::spawn_blocking;

    use super::FsSessionStore;
    use crate::outpost::proxy::{claims::Claims, oauth::new_session_id, session::SessionData};

    fn data(sub: &str) -> SessionData {
        SessionData {
            claims: Some(Claims {
                sub: sub.to_owned(),
                sid: "sid".to_owned(),
                ..Claims::default()
            }),
        }
    }

    #[tokio::test]
    async fn save_and_load() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        let session = data("user");

        store
            .save("abc", &session, Duration::from_mins(1))
            .await
            .expect("save");
        let loaded = store.load("abc").await.expect("load");

        assert_eq!(loaded, Some(session));
    }

    #[tokio::test(flavor = "multi_thread")]
    async fn saved_session_is_complete_when_save_returns() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        let session = data("user");

        let mut tasks = tokio::task::JoinSet::new();
        for task in 0_u32..32 {
            let (store, session) = (store.clone(), session.clone());
            tasks.spawn(async move {
                for i in 0_u32..200 {
                    let sid = format!("{task}-{i}");
                    store
                        .save(&sid, &session, Duration::from_mins(1))
                        .await
                        .expect("save");
                    let loaded = store.load(&sid).await.expect("load");
                    assert_eq!(loaded.as_ref(), Some(&session), "incomplete session file");
                }
            });
        }
        while let Some(result) = tasks.join_next().await {
            result.expect("task");
        }
    }

    fn file_names(dir: &TempDir) -> Vec<OsString> {
        std::fs::read_dir(dir.path())
            .expect("read dir")
            .map(|entry| entry.expect("entry").file_name())
            .collect()
    }

    #[test]
    fn cancelled_save_changes_nothing() {
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .max_blocking_threads(1)
            .build()
            .expect("runtime");
        runtime.block_on(async {
            let dir = tempdir().expect("tempdir");
            let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
            let session = data("previous login");
            store
                .save("abc", &session, Duration::from_mins(1))
                .await
                .expect("save");

            // Occupy the only blocking thread, so that the save cannot end before
            // it is dropped, as when a client disconnects.
            let (release, wait) = std::sync::mpsc::channel::<()>();
            let busy = spawn_blocking(move || wait.recv());
            let cancelled = data("cancelled");
            let save = store.save("abc", &cancelled, Duration::from_mins(1));
            assert!(save.now_or_never().is_none());
            drop(release);
            assert!(busy.await.expect("busy task").is_err());

            // The thread runs tasks in order, so this waits for the dropped save.
            spawn_blocking(|| ()).await.expect("last task");
            assert_eq!(file_names(&dir), ["session_abc"]);
            let loaded = store.load("abc").await.expect("load");
            assert_eq!(loaded, Some(session));
        });
    }

    #[tokio::test]
    async fn failed_save_leaves_no_temporary_file() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        // The rename cannot replace a directory with a file.
        std::fs::create_dir_all(store.path("abc")).expect("mkdir");

        let err = store
            .save("abc", &data("user"), Duration::from_mins(1))
            .await
            .expect_err("save must fail");

        let err = err.downcast::<std::io::Error>().expect("io error");
        assert_eq!(err.kind(), ErrorKind::IsADirectory);
        assert_eq!(file_names(&dir), ["session_abc"]);
    }

    /// Runs itself again in a child process with a file size limit of zero, because
    /// the limit applies to the whole process. Only tested on Linux.
    #[cfg(target_os = "linux")]
    #[test]
    fn failed_write_keeps_the_previous_session() {
        const DIR: &str = "AK_TEST_FAILED_WRITE_DIR";
        let runtime = tokio::runtime::Runtime::new().expect("runtime");

        if let Some(dir) = std::env::var_os(DIR) {
            let store = FsSessionStore::new(dir.into()).expect("store");
            let err = runtime
                .block_on(store.save("abc", &data("new"), Duration::from_mins(1)))
                .expect_err("save must fail");
            let err = err.downcast::<std::io::Error>().expect("io error");
            assert_eq!(err.kind(), ErrorKind::FileTooLarge);
            return;
        }

        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        let session = data("old");
        runtime
            .block_on(store.save("abc", &session, Duration::from_mins(1)))
            .expect("save");

        let (_, module) = module_path!().split_once("::").expect("module path");
        let test = format!("{module}::failed_write_keeps_the_previous_session");
        let output = std::process::Command::new("sh")
            .args(["-c", r#"trap "" XFSZ; ulimit -f 0; exec "$0" "$@""#])
            .arg(std::env::current_exe().expect("test binary"))
            .args(["--exact", &test, "--nocapture"])
            .env(DIR, dir.path())
            // The limit would truncate a coverage profile and break the report.
            .env("LLVM_PROFILE_FILE", "/dev/null")
            .output()
            .expect("child");
        let stdout = String::from_utf8_lossy(&output.stdout);
        assert!(output.status.success(), "{output:?}");
        assert!(stdout.contains("1 passed"), "{output:?}");

        assert_eq!(file_names(&dir), ["session_abc"]);
        let loaded = runtime.block_on(store.load("abc")).expect("load");
        assert_eq!(loaded, Some(session));
    }

    #[tokio::test]
    async fn cleanup_removes_only_abandoned_temporary_files() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        let old = std::time::SystemTime::now() - 2 * super::TMP_FILE_MAX_AGE;
        let create = |path: &std::path::Path, modified| {
            let file = std::fs::File::create(path).expect("create");
            file.set_modified(modified).expect("set mtime");
        };
        let abandoned = store.tmp_path(&new_session_id());
        let recent = store.tmp_path(&new_session_id());
        let in_use = store.tmp_path(&new_session_id());
        // The store writes both UUIDs in the hyphenated form.
        let (sid, id) = (new_session_id(), new_session_id());
        let unrelated = [
            format!(".session_{sid}.backup.tmp"),
            format!(".session_backup.{id}.tmp"),
            format!(".session_{sid}.{}.tmp", id.replace('-', "")),
        ]
        .map(|name| dir.path().join(name));
        create(&abandoned, old);
        create(&recent, std::time::SystemTime::now());
        let running_save = super::create_tmp(&in_use).expect("create");
        running_save.set_modified(old).expect("set mtime");
        for path in &unrelated {
            create(path, old);
        }

        let link = store.tmp_path(&new_session_id());
        std::os::unix::fs::symlink(&unrelated[0], &link).expect("symlink");

        store.cleanup().await.expect("cleanup");

        assert!(!abandoned.exists());
        assert!(link.is_symlink());
        assert!(recent.exists());
        assert!(in_use.exists());
        assert!(unrelated.iter().all(|path| path.exists()));

        drop(running_save);
        store.cleanup().await.expect("cleanup");
        assert!(!in_use.exists());
    }

    #[tokio::test]
    async fn load_ignores_unreadable_file() {
        // A session left behind by the old Go proxy isn't our JSON format.
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        let path = dir.path().join("session_legacy");
        std::fs::write(&path, b"securecookie-or-gob-blob, not json").expect("write legacy file");

        // It loads as absent (→ re-login) and is removed so it isn't reprocessed.
        assert_eq!(store.load("legacy").await.expect("load"), None);
        assert!(!path.exists());
    }

    #[tokio::test]
    async fn load_missing_returns_none() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");

        assert_eq!(store.load("nope").await.expect("load"), None);
    }

    #[tokio::test]
    async fn expired_returns_none() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");

        store
            .save("e", &data("user"), Duration::from_secs(0))
            .await
            .expect("save");

        assert_eq!(store.load("e").await.expect("load"), None);
    }

    #[tokio::test]
    async fn cleanup_removes_only_expired() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");

        store
            .save("live", &data("user"), Duration::from_mins(1))
            .await
            .expect("save");
        store
            .save("dead", &data("user"), Duration::from_secs(0))
            .await
            .expect("save");

        store.cleanup().await.expect("cleanup");

        assert!(dir.path().join("session_live").exists());
        assert!(!dir.path().join("session_dead").exists());
    }

    #[tokio::test]
    async fn session_file_is_owner_only() {
        use std::os::unix::fs::PermissionsExt as _;

        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        store
            .save("abc", &data("user"), Duration::from_mins(1))
            .await
            .expect("save");

        let mode = std::fs::metadata(dir.path().join("session_abc"))
            .expect("metadata")
            .permissions()
            .mode();
        assert_eq!(mode & 0o777, 0o600);
    }

    #[tokio::test]
    async fn cleanup_skips_while_locked() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");
        store
            .save("dead", &data("user"), Duration::from_secs(0))
            .await
            .expect("save");

        // Hold the cleanup lock as another process would.
        let held =
            std::fs::File::create(dir.path().join(super::CLEANUP_LOCK_FILE)).expect("lock file");
        held.lock().expect("acquire lock");

        // The sweep is skipped, so the expired file survives.
        store.cleanup().await.expect("cleanup");
        assert!(dir.path().join("session_dead").exists());

        // Once released, the next sweep removes it.
        held.unlock().expect("release lock");
        store.cleanup().await.expect("cleanup");
        assert!(!dir.path().join("session_dead").exists());
    }

    #[tokio::test]
    async fn logout_deletes_matching_only() {
        let dir = tempdir().expect("tempdir");
        let store = FsSessionStore::new(dir.path().to_path_buf()).expect("store");

        store
            .save("a", &data("target"), Duration::from_mins(1))
            .await
            .expect("save");
        store
            .save("b", &data("other"), Duration::from_mins(1))
            .await
            .expect("save");

        let filter: &(dyn Fn(&Claims) -> bool + Send + Sync) = &|claims| claims.sub == "target";
        store.logout(filter).await.expect("logout");

        assert_eq!(store.load("a").await.expect("load"), None);
        assert!(store.load("b").await.expect("load").is_some());
    }
}
