//! The Unix socket the KDC's `kdcpolicy` plugin asks for decisions.
//!
//! `krb5kdc` calls the plugin synchronously on its event loop, once per AS and TGS request.
//! The plugin opens a connection, sends one request and reads one verdict:
//!
//! ```text
//! request:  "AKP1" | kind u8 (1 = AS, 2 = TGS) | client_len u16 BE | server_len u16 BE
//!           | client | server
//! response: "AKP1" | verdict u8
//! ```
//!
//! Each name is at most [`MAX_NAME_LEN`] bytes. A connection gets [`REQUEST_TIMEOUT`] in total
//! to send its request and receive the verdict; a malformed request gets
//! [`Verdict::Unavailable`], a slow one is closed. The plugin denies on anything but a
//! well-formed allow.

use std::{
    os::unix::fs::{DirBuilderExt as _, FileTypeExt as _, PermissionsExt as _},
    path::Path,
    sync::Arc,
};

use eyre::{Result, WrapErr as _, eyre};
use tokio::{
    io::{AsyncReadExt as _, AsyncWriteExt as _},
    net::{UnixListener, UnixStream},
    sync::Semaphore,
    time::{Duration, sleep, timeout},
};
use tracing::{debug, trace, warn};

use super::policy::{Decisions, Kind, MAX_NAME_LEN, Verdict};

/// Environment variable the plugin reads the socket path from.
pub(crate) const SOCKET_ENV: &str = "AUTHENTIK_KDCPOLICY_SOCKET";
/// Time a connection gets for its whole exchange. The plugin uses the same timeout.
pub(crate) const REQUEST_TIMEOUT: Duration = Duration::from_millis(100);
/// The socket is for the KDC, which runs as the outpost user, only.
pub(crate) const SOCKET_MODE: u32 = 0o600;

const MAGIC: &[u8; 4] = b"AKP1";
const HEADER_LEN: usize = 4 + 1 + 2 + 2;
const MAX_REQUEST_LEN: usize = HEADER_LEN + 2 * MAX_NAME_LEN;
pub(crate) const RESPONSE_LEN: usize = 4 + 1;
/// Connections handled at once. The KDC is single-threaded and sends one at a time; this only
/// bounds what a misbehaving local client can make the outpost hold.
const MAX_CONNECTIONS: usize = 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum FrameError {
    Truncated,
    BadMagic,
    UnknownKind(u8),
    BadLength,
    TrailingBytes,
    NotUtf8,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Request<'a> {
    pub(crate) kind: Kind,
    pub(crate) client: &'a str,
    pub(crate) server: &'a str,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Header {
    kind: Kind,
    client_len: usize,
    server_len: usize,
}

impl Header {
    const fn body_len(self) -> usize {
        self.client_len + self.server_len
    }
}

fn name_len(bytes: [u8; 2]) -> Result<usize, FrameError> {
    let len = usize::from(u16::from_be_bytes(bytes));
    if len == 0 || len > MAX_NAME_LEN {
        return Err(FrameError::BadLength);
    }
    Ok(len)
}

fn decode_header(header: &[u8]) -> Result<Header, FrameError> {
    let [m0, m1, m2, m3, kind, c0, c1, s0, s1] = *header else {
        return Err(FrameError::Truncated);
    };
    if [m0, m1, m2, m3] != *MAGIC {
        return Err(FrameError::BadMagic);
    }
    let kind = Kind::from_code(kind).ok_or(FrameError::UnknownKind(kind))?;
    Ok(Header {
        kind,
        client_len: name_len([c0, c1])?,
        server_len: name_len([s0, s1])?,
    })
}

/// Decode exactly one request frame, with nothing before or after it.
pub(crate) fn decode(frame: &[u8]) -> Result<Request<'_>, FrameError> {
    let (header, body) = frame
        .split_at_checked(HEADER_LEN)
        .ok_or(FrameError::Truncated)?;
    let header = decode_header(header)?;
    if body.len() < header.body_len() {
        return Err(FrameError::Truncated);
    }
    if body.len() > header.body_len() {
        return Err(FrameError::TrailingBytes);
    }
    let (client, server) = body.split_at(header.client_len);
    Ok(Request {
        kind: header.kind,
        client: str::from_utf8(client).map_err(|_| FrameError::NotUtf8)?,
        server: str::from_utf8(server).map_err(|_| FrameError::NotUtf8)?,
    })
}

#[cfg(test)]
pub(crate) fn encode_request(kind: Kind, client: &str, server: &str) -> Vec<u8> {
    let mut frame = Vec::with_capacity(HEADER_LEN + client.len() + server.len());
    frame.extend_from_slice(MAGIC);
    frame.push(kind.code());
    frame.extend_from_slice(
        &u16::try_from(client.len())
            .expect("short name")
            .to_be_bytes(),
    );
    frame.extend_from_slice(
        &u16::try_from(server.len())
            .expect("short name")
            .to_be_bytes(),
    );
    frame.extend_from_slice(client.as_bytes());
    frame.extend_from_slice(server.as_bytes());
    frame
}

pub(crate) fn encode_response(verdict: Verdict) -> [u8; RESPONSE_LEN] {
    let [m0, m1, m2, m3] = *MAGIC;
    [m0, m1, m2, m3, verdict.code()]
}

/// Bind the socket at `path`, replacing a stale socket from an earlier run, with mode
/// [`SOCKET_MODE`].
pub(crate) fn bind(path: &Path) -> Result<UnixListener> {
    if let Some(parent) = path.parent()
        && !parent.exists()
    {
        std::fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(parent)
            .wrap_err_with(|| format!("failed to create {}", parent.display()))?;
    }
    match std::fs::symlink_metadata(path) {
        Ok(meta) if meta.file_type().is_socket() => std::fs::remove_file(path)
            .wrap_err_with(|| format!("failed to remove stale socket {}", path.display()))?,
        Ok(_) => {
            return Err(eyre!(
                "{} exists and isn't a socket, refusing to replace it",
                path.display()
            ));
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
        Err(err) => return Err(err).wrap_err_with(|| format!("failed to stat {}", path.display())),
    }
    let listener = UnixListener::bind(path)
        .wrap_err_with(|| format!("failed to listen on {}", path.display()))?;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(SOCKET_MODE))?;
    Ok(listener)
}

async fn answer(stream: &mut UnixStream, decisions: &Decisions) -> std::io::Result<Verdict> {
    let mut buf = [0_u8; MAX_REQUEST_LEN];
    let Some((header, _)) = buf.split_at_mut_checked(HEADER_LEN) else {
        return Ok(Verdict::Unavailable);
    };
    stream.read_exact(header).await?;
    let header = match decode_header(header) {
        Ok(header) => header,
        Err(err) => {
            debug!(?err, "malformed policy request");
            return Ok(Verdict::Unavailable);
        }
    };
    let frame_len = HEADER_LEN + header.body_len();
    let Some(body) = buf.get_mut(HEADER_LEN..frame_len) else {
        return Ok(Verdict::Unavailable);
    };
    stream.read_exact(body).await?;
    // The plugin sends a single frame and waits for the verdict, so anything already queued
    // after it isn't the plugin talking
    if matches!(stream.try_read(&mut [0_u8; 1]), Ok(n) if n > 0) {
        debug!(err = ?FrameError::TrailingBytes, "malformed policy request");
        return Ok(Verdict::Unavailable);
    }
    let Some(frame) = buf.get(..frame_len) else {
        return Ok(Verdict::Unavailable);
    };
    Ok(match decode(frame) {
        Ok(request) => {
            let verdict = decisions.decide(request.client, request.server);
            trace!(
                kind = ?request.kind,
                client = request.client,
                server = request.server,
                ?verdict,
                "policy decision"
            );
            verdict
        }
        Err(err) => {
            debug!(?err, "malformed policy request");
            Verdict::Unavailable
        }
    })
}

async fn handle(mut stream: UnixStream, decisions: &Decisions) {
    let exchange = async {
        let verdict = answer(&mut stream, decisions).await?;
        stream.write_all(&encode_response(verdict)).await?;
        stream.shutdown().await
    };
    match timeout(REQUEST_TIMEOUT, exchange).await {
        Ok(Ok(())) => {}
        Ok(Err(err)) => debug!(?err, "policy connection failed"),
        Err(_) => debug!("policy connection timed out"),
    }
}

/// Answer policy requests on `listener` until `shutdown` completes.
pub(crate) async fn serve<S: Future<Output = ()>>(
    listener: UnixListener,
    decisions: Arc<Decisions>,
    shutdown: S,
) {
    tokio::pin!(shutdown);
    let limit = Arc::new(Semaphore::new(MAX_CONNECTIONS));
    loop {
        let permit = tokio::select! {
            permit = Arc::clone(&limit).acquire_owned() => match permit {
                Ok(permit) => permit,
                Err(_) => return,
            },
            () = &mut shutdown => return,
        };
        let accepted = tokio::select! {
            accepted = listener.accept() => accepted,
            () = &mut shutdown => return,
        };
        match accepted {
            Ok((stream, _)) => {
                let decisions = Arc::clone(&decisions);
                tokio::spawn(async move {
                    handle(stream, &decisions).await;
                    drop(permit);
                });
            }
            Err(err) => {
                // Out of file descriptors and the like; don't spin
                warn!(?err, "failed to accept a policy connection");
                sleep(Duration::from_millis(10)).await;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{
        io::{Read as _, Write as _},
        os::unix::fs::PermissionsExt as _,
        path::PathBuf,
        sync::{
            Arc,
            atomic::{AtomicUsize, Ordering},
        },
    };

    use tempfile::TempDir;
    use tokio::{
        io::{AsyncReadExt as _, AsyncWriteExt as _},
        net::UnixStream,
        sync::oneshot,
        task::JoinHandle,
        time::{Duration, Instant, sleep, timeout},
    };

    use super::{
        FrameError, HEADER_LEN, MAGIC, REQUEST_TIMEOUT, RESPONSE_LEN, Request, bind, decode,
        encode_request, encode_response, serve,
    };
    use crate::outpost::kerberos::policy::{
        Decisions, Kind, MAX_NAME_LEN, Verdict,
        tests::{COMPUTED_AT, REALM, fixture},
    };

    const ALICE: &str = "alice@AUTHENTIK.TEST";
    const NFS: &str = "nfs/nfs.authentik.test@AUTHENTIK.TEST";

    #[test]
    fn codec_round_trip() {
        for kind in [Kind::As, Kind::Tgs] {
            let frame = encode_request(kind, ALICE, NFS);
            assert_eq!(&frame[..4], MAGIC);
            assert_eq!(
                decode(&frame),
                Ok(Request {
                    kind,
                    client: ALICE,
                    server: NFS
                })
            );
        }
        let longest = "a".repeat(MAX_NAME_LEN);
        let frame = encode_request(Kind::Tgs, &longest, &longest);
        assert_eq!(
            decode(&frame).map(|r| (r.client.len(), r.server.len())),
            Ok((MAX_NAME_LEN, MAX_NAME_LEN))
        );
        for verdict in [
            Verdict::Allow,
            Verdict::ClientNotEligible,
            Verdict::ServiceDenied,
            Verdict::Unavailable,
        ] {
            let response = encode_response(verdict);
            assert_eq!(&response[..4], MAGIC);
            assert_eq!(Verdict::from_code(response[4]), verdict);
        }
        assert_eq!(encode_response(Verdict::Allow), *b"AKP1\x00");
        assert_eq!(encode_response(Verdict::Unavailable), *b"AKP1\x03");
    }

    #[test]
    fn codec_rejects_malformed_frames() {
        let frame = encode_request(Kind::As, ALICE, NFS);
        for len in 0..frame.len() {
            assert_eq!(
                decode(&frame[..len]),
                Err(FrameError::Truncated),
                "prefix of {len}"
            );
        }

        let mut trailing = frame.clone();
        trailing.push(b'x');
        assert_eq!(decode(&trailing), Err(FrameError::TrailingBytes));

        for magic in [b"AKP2", b"akp1", b"\0\0\0\0"] {
            let mut bad = frame.clone();
            bad[..4].copy_from_slice(magic);
            assert_eq!(decode(&bad), Err(FrameError::BadMagic));
        }

        for kind in [0_u8, 3, 255] {
            let mut bad = frame.clone();
            bad[4] = kind;
            assert_eq!(decode(&bad), Err(FrameError::UnknownKind(kind)));
        }

        for (offset, len) in [(5, 0_u16), (5, 1025), (5, u16::MAX), (7, 0), (7, 1025)] {
            let mut bad = frame.clone();
            bad[offset..offset + 2].copy_from_slice(&len.to_be_bytes());
            assert_eq!(
                decode(&bad),
                Err(FrameError::BadLength),
                "length {len} at {offset}"
            );
        }

        let mut bad = encode_request(Kind::As, "al\u{e9}ce@AUTHENTIK.TEST", NFS);
        // Turn the two-byte é into an invalid sequence
        bad[HEADER_LEN + 2] = 0xff;
        assert_eq!(decode(&bad), Err(FrameError::NotUtf8));
    }

    struct Server {
        _dir: TempDir,
        path: PathBuf,
        decisions: Arc<Decisions>,
        stop: Option<oneshot::Sender<()>>,
        handle: JoinHandle<()>,
    }

    impl Server {
        async fn stop(mut self) {
            drop(self.stop.take());
            timeout(Duration::from_secs(5), &mut self.handle)
                .await
                .expect("server stopped")
                .expect("join");
        }
    }

    fn start(decisions: Decisions) -> Server {
        let dir = TempDir::new().expect("tempdir");
        let path = dir.path().join("run/kdcpolicy.sock");
        let listener = bind(&path).expect("bind");
        let decisions = Arc::new(decisions);
        let (stop, stopped) = oneshot::channel::<()>();
        let handle = tokio::spawn(serve(listener, Arc::clone(&decisions), async move {
            let _ = stopped.await;
        }));
        Server {
            _dir: dir,
            path,
            decisions,
            stop: Some(stop),
            handle,
        }
    }

    /// Decisions at a fixed time a minute after the fixtures were computed
    fn fixed_decisions() -> Decisions {
        Decisions::with_clock(Box::new(|| COMPUTED_AT + time::Duration::seconds(60)))
    }

    fn loaded() -> Decisions {
        let decisions = fixed_decisions();
        decisions.apply_fetch(Ok(Some(fixture("realm"))), REALM);
        decisions
    }

    /// Connect like the plugin does. Its blocking `connect()` waits (up to its 100ms send
    /// timeout) while the listen backlog is full; a non-blocking one fails at once instead,
    /// with `ECONNREFUSED` on macOS, whose backlog is capped at 128, or `EAGAIN` on Linux.
    async fn connect(path: &PathBuf) -> std::io::Result<UnixStream> {
        let deadline = Instant::now() + REQUEST_TIMEOUT;
        loop {
            match UnixStream::connect(path).await {
                Err(err)
                    if matches!(
                        err.kind(),
                        std::io::ErrorKind::ConnectionRefused | std::io::ErrorKind::WouldBlock
                    ) && Instant::now() < deadline =>
                {
                    sleep(Duration::from_millis(1)).await;
                }
                result => return result,
            }
        }
    }

    async fn ask(path: &PathBuf, frame: &[u8]) -> std::io::Result<Vec<u8>> {
        let mut stream = connect(path).await?;
        stream.write_all(frame).await?;
        let mut response = Vec::new();
        stream.read_to_end(&mut response).await?;
        Ok(response)
    }

    async fn verdict(path: &PathBuf, client: &str, server: &str) -> Verdict {
        let response = ask(path, &encode_request(Kind::Tgs, client, server))
            .await
            .expect("exchange");
        assert_eq!(response.len(), RESPONSE_LEN, "{response:?}");
        assert_eq!(&response[..4], MAGIC);
        Verdict::from_code(response[4])
    }

    #[tokio::test]
    async fn socket_mode_is_0600() {
        let server = start(fixed_decisions());
        let mode = std::fs::metadata(&server.path)
            .expect("socket")
            .permissions()
            .mode()
            & 0o7777;
        assert_eq!(mode, 0o600);
        server.stop().await;
    }

    #[tokio::test]
    async fn bind_replaces_stale_socket_but_not_files() {
        let dir = TempDir::new().expect("tempdir");
        let path = dir.path().join("kdcpolicy.sock");
        drop(bind(&path).expect("first bind"));
        // The socket file is left behind, like after a crash
        assert!(path.exists());
        drop(bind(&path).expect("rebind over a stale socket"));

        let file = dir.path().join("not-a-socket");
        std::fs::write(&file, "keep").expect("write");
        let _err = bind(&file).expect_err("replaced a regular file");
        assert_eq!(std::fs::read_to_string(&file).expect("read"), "keep");
    }

    #[tokio::test]
    async fn answers_from_decisions() {
        let server = start(fixed_decisions());
        // Nothing fetched yet
        assert_eq!(
            verdict(&server.path, ALICE, NFS).await,
            Verdict::Unavailable
        );

        server
            .decisions
            .apply_fetch(Ok(Some(fixture("realm"))), REALM);
        assert_eq!(verdict(&server.path, ALICE, NFS).await, Verdict::Allow);
        assert_eq!(
            verdict(&server.path, "bob@AUTHENTIK.TEST", NFS).await,
            Verdict::ServiceDenied
        );
        assert_eq!(
            verdict(&server.path, "carol@AUTHENTIK.TEST", NFS).await,
            Verdict::ClientNotEligible
        );
        server.stop().await;
    }

    /// Fail-closed: a client that sends nothing is cut off at the deadline
    #[tokio::test]
    async fn silent_client_is_closed() {
        let server = start(loaded());
        let mut stream = UnixStream::connect(&server.path).await.expect("connect");
        let started = Instant::now();
        let mut response = Vec::new();
        let read = timeout(Duration::from_secs(2), stream.read_to_end(&mut response))
            .await
            .expect("server closed the connection");
        let elapsed = started.elapsed();
        assert!(read.is_ok() || response.is_empty());
        assert!(response.is_empty(), "{response:?}");
        assert!(elapsed >= Duration::from_millis(90), "{elapsed:?}");
        assert!(elapsed < Duration::from_millis(500), "{elapsed:?}");
        server.stop().await;
    }

    /// Fail-closed: a byte at a time doesn't keep the connection open past the deadline
    #[tokio::test]
    async fn slowloris_hits_the_deadline() {
        let server = start(loaded());
        let frame = encode_request(Kind::Tgs, ALICE, NFS);
        let mut stream = UnixStream::connect(&server.path).await.expect("connect");
        let started = Instant::now();
        let mut sent = 0_usize;
        for byte in &frame {
            if stream.write_all(&[*byte]).await.is_err() {
                break;
            }
            sent += 1;
            sleep(Duration::from_millis(20)).await;
            if started.elapsed() > Duration::from_millis(400) {
                break;
            }
        }
        let mut response = Vec::new();
        let _ = timeout(Duration::from_secs(2), stream.read_to_end(&mut response))
            .await
            .expect("server closed the connection");
        assert!(sent < frame.len(), "the whole frame got through");
        assert!(response.is_empty(), "got a verdict: {response:?}");
        server.stop().await;
    }

    /// Fail-closed: an oversized length is refused from the header alone, without waiting for
    /// (or allocating) the body it announces
    #[tokio::test]
    async fn oversized_length_is_denied_at_once() {
        let server = start(loaded());
        let mut header = Vec::from(*MAGIC);
        header.push(Kind::Tgs.code());
        header.extend_from_slice(&u16::MAX.to_be_bytes());
        header.extend_from_slice(&5_u16.to_be_bytes());
        let started = Instant::now();
        let mut stream = UnixStream::connect(&server.path).await.expect("connect");
        stream.write_all(&header).await.expect("write");
        let mut response = Vec::new();
        stream.read_to_end(&mut response).await.expect("read");
        assert!(
            started.elapsed() < REQUEST_TIMEOUT,
            "{:?}",
            started.elapsed()
        );
        assert_eq!(response, encode_response(Verdict::Unavailable));
        server.stop().await;
    }

    /// Fail-closed: garbage gets a deny (or a closed connection), never an allow
    #[tokio::test]
    async fn garbage_is_denied() {
        let server = start(loaded());
        let mut trailing = encode_request(Kind::Tgs, ALICE, NFS);
        trailing.extend_from_slice(b"more");
        let mut unknown_kind = encode_request(Kind::Tgs, ALICE, NFS);
        unknown_kind[4] = 9;
        let mut not_utf8 = encode_request(Kind::Tgs, ALICE, NFS);
        not_utf8[HEADER_LEN] = 0xff;
        for frame in [
            b"GET / HTTP/1.1\r\n\r\n".to_vec(),
            b"AKP1\x01\x00\x00\x00\x00".to_vec(),
            vec![0_u8; 64],
            trailing,
            unknown_kind,
            not_utf8,
        ] {
            let response = ask(&server.path, &frame).await.unwrap_or_default();
            assert!(
                response.is_empty() || response == encode_response(Verdict::Unavailable),
                "{frame:?} got {response:?}"
            );
        }
        // And the server still answers properly afterwards
        assert_eq!(verdict(&server.path, ALICE, NFS).await, Verdict::Allow);
        server.stop().await;
    }

    /// 200 concurrent connections while the decision set is replaced: every answer comes from
    /// the old or the new set, and none fails
    #[tokio::test(flavor = "multi_thread", worker_threads = 4)]
    async fn concurrent_requests_across_a_swap() {
        let server = start(loaded());
        let path = server.path.clone();
        let answered = Arc::new(AtomicUsize::new(0));
        let mut clients = Vec::new();
        for _ in 0_u32..200 {
            let path = path.clone();
            let answered = Arc::clone(&answered);
            clients.push(tokio::spawn(async move {
                let mut verdicts = Vec::new();
                for _ in 0_u32..5 {
                    verdicts.push(verdict(&path, ALICE, NFS).await);
                    answered.fetch_add(1, Ordering::SeqCst);
                    tokio::task::yield_now().await;
                }
                verdicts
            }));
        }
        // Swap once some, but not all, answers are in
        while answered.load(Ordering::SeqCst) < 100 {
            sleep(Duration::from_millis(1)).await;
        }
        let mut next = fixture("realm");
        next.version = "b".repeat(64);
        next.services[0].allowed = vec![1];
        server.decisions.apply_fetch(Ok(Some(next)), REALM);
        let swapped_at = answered.load(Ordering::SeqCst);

        let mut allowed = 0_usize;
        let mut denied = 0_usize;
        for client in clients {
            for verdict in client.await.expect("client") {
                match verdict {
                    Verdict::Allow => allowed += 1,
                    Verdict::ServiceDenied => denied += 1,
                    other => panic!("unexpected verdict {other:?}"),
                }
            }
        }
        eprintln!("swapped after {swapped_at} answers: {allowed} allowed, {denied} denied");
        assert_eq!(allowed + denied, 1000);
        assert!(allowed >= 100, "{allowed} allowed");
        assert!(
            swapped_at == 1000 || denied > 0,
            "{denied} denied after the swap at {swapped_at}"
        );
        assert_eq!(verdict(&path, ALICE, NFS).await, Verdict::ServiceDenied);
        server.stop().await;
    }

    /// Round-trip time of one plugin-style exchange (connect, request, verdict) with blocking
    /// I/O, as the plugin does it. Run with `--nocapture` to see the numbers.
    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn round_trip_time() {
        const ROUNDS: usize = 2000;
        let server = start(loaded());
        let path = server.path.clone();
        let mut samples = tokio::task::spawn_blocking(move || {
            let frame = encode_request(Kind::Tgs, ALICE, NFS);
            let mut samples = Vec::with_capacity(ROUNDS);
            for _ in 0..ROUNDS {
                let started = std::time::Instant::now();
                let mut stream = std::os::unix::net::UnixStream::connect(&path).expect("connect");
                stream.write_all(&frame).expect("write");
                let mut response = [0_u8; RESPONSE_LEN];
                stream.read_exact(&mut response).expect("read");
                samples.push(started.elapsed());
                assert_eq!(response, encode_response(Verdict::Allow));
            }
            samples
        })
        .await
        .expect("join");
        samples.sort_unstable();
        let total: Duration = samples.iter().sum();
        let mean = total / u32::try_from(ROUNDS).expect("rounds");
        let p50 = samples[ROUNDS / 2];
        let p99 = samples[ROUNDS * 99 / 100];
        eprintln!(
            "policy socket round trip over {ROUNDS} requests: mean {mean:?}, p50 {p50:?}, p99 {p99:?}"
        );
        assert!(p99 < Duration::from_millis(20), "p99 {p99:?}");
        server.stop().await;
    }
}
