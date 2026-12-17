//! authentik's ticket decisions, and the rules the KDC enforces with them.
//!
//! authentik evaluates its policy bindings ahead of time and publishes the result as a decision
//! set: which users may get initial tickets, which service principals act as machines, and which
//! users each registered service accepts. The outpost holds the latest set in memory and answers
//! the KDC's `kdcpolicy` plugin from it (see `policy_socket`). Everything fails closed: no set
//! yet, a stale set, or anything unknown is a deny.

use std::{
    collections::{HashMap, HashSet},
    fmt,
    sync::Arc,
};

use ak_client::{
    apis::{
        Error as ApiError,
        configuration::Configuration,
        outposts_api::{OutpostsKerberosPolicyRetrieveError, outposts_kerberos_policy_retrieve},
    },
    models::{KerberosPolicy, KerberosPolicyService},
};
use arc_swap::ArcSwapOption;
use eyre::{Result, WrapErr as _, eyre};
use serde::Deserialize;
use time::{Duration, OffsetDateTime, UtcDateTime, format_description::well_known::Rfc3339};
use tracing::{info, warn};

/// Longest principal name, or other string, accepted in a decision set or on the policy socket.
pub(crate) const MAX_NAME_LEN: usize = 1024;

/// Which KDC exchange a request comes from.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Kind {
    /// Initial tickets (`kinit`), including AS requests for a service directly.
    As,
    /// Tickets obtained with a TGT: service tickets, renewal, validation, forwarded TGTs.
    Tgs,
}

impl Kind {
    #[cfg(test)]
    pub(crate) const fn code(self) -> u8 {
        match self {
            Self::As => 1,
            Self::Tgs => 2,
        }
    }

    pub(crate) const fn from_code(code: u8) -> Option<Self> {
        match code {
            1 => Some(Self::As),
            2 => Some(Self::Tgs),
            _ => None,
        }
    }
}

/// The answer for one request. The plugin maps each to a fixed KDC error and status string.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Verdict {
    Allow,
    /// `KRB5KDC_ERR_CLIENT_REVOKED`, `AUTHENTIK_CLIENT_NOT_ELIGIBLE`
    ClientNotEligible,
    /// `KRB5KDC_ERR_POLICY`, `AUTHENTIK_SERVICE_DENIED`
    ServiceDenied,
    /// `KRB5KDC_ERR_POLICY`, `AUTHENTIK_POLICY_UNAVAILABLE`: no decisions, stale decisions, or a
    /// malformed request.
    Unavailable,
}

impl Verdict {
    pub(crate) const fn code(self) -> u8 {
        match self {
            Self::Allow => 0,
            Self::ClientNotEligible => 1,
            Self::ServiceDenied => 2,
            Self::Unavailable => 3,
        }
    }

    #[cfg(test)]
    pub(crate) const fn from_code(code: u8) -> Self {
        match code {
            0 => Self::Allow,
            1 => Self::ClientNotEligible,
            2 => Self::ServiceDenied,
            _ => Self::Unavailable,
        }
    }
}

/// The policy endpoint's response body, field for field.
///
/// Integers are kept signed and wide so that anything authentik or the generated client hands
/// over is representable, and all validation happens in [`DecisionSet::from_payload`].
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub(crate) struct PolicyPayload {
    /// Hex sha256 of the decision content.
    pub(crate) version: String,
    /// RFC 3339 time authentik computed the decisions.
    pub(crate) computed_at: String,
    /// Seconds after `computed_at` the decisions may be used.
    pub(crate) max_age: i64,
    /// Client principals of users. `eligible` and `services[].allowed` index into this.
    pub(crate) principals: Vec<String>,
    /// Users who may get initial tickets and renew TGTs.
    pub(crate) eligible: Vec<i64>,
    /// Registered service principals, which may act as clients and get TGTs.
    pub(crate) machines: Vec<String>,
    /// Registered services and the users allowed to get tickets for them.
    pub(crate) services: Vec<PolicyService>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub(crate) struct PolicyService {
    pub(crate) principal: String,
    pub(crate) allowed: Vec<i64>,
}

impl From<KerberosPolicyService> for PolicyService {
    fn from(service: KerberosPolicyService) -> Self {
        Self {
            principal: service.principal,
            allowed: service.allowed.into_iter().map(i64::from).collect(),
        }
    }
}

impl From<KerberosPolicy> for PolicyPayload {
    fn from(policy: KerberosPolicy) -> Self {
        Self {
            version: policy.version,
            // Back to RFC 3339, keeping the offset and sub-second precision authentik sent;
            // `DecisionSet::from_payload` parses and validates it like any other payload
            computed_at: policy.computed_at.to_rfc3339(),
            max_age: i64::from(policy.max_age),
            principals: policy.principals,
            eligible: policy.eligible.into_iter().map(i64::from).collect(),
            machines: policy.machines,
            services: policy
                .services
                .into_iter()
                .map(PolicyService::from)
                .collect(),
        }
    }
}

/// Fetch the realm's current decisions from authentik.
///
/// `Ok(None)` means authentik has no decisions for the realm yet: the policy endpoint answers
/// 404 until the first compute. The caller keeps what it has either way.
pub(crate) async fn fetch_policy(
    api_config: &Configuration,
    provider_pk: i32,
) -> Result<Option<PolicyPayload>> {
    policy_response(outposts_kerberos_policy_retrieve(api_config, provider_pk).await)
}

/// Interpret the policy endpoint's response. A 404 is recognised by its status alone: its
/// body doesn't reliably deserialize into the generated error type.
fn policy_response(
    response: Result<KerberosPolicy, ApiError<OutpostsKerberosPolicyRetrieveError>>,
) -> Result<Option<PolicyPayload>> {
    match response {
        Ok(policy) => Ok(Some(policy.into())),
        Err(ApiError::ResponseError(content))
            if content.status == reqwest::StatusCode::NOT_FOUND =>
        {
            Ok(None)
        }
        Err(err) => Err(err).wrap_err("failed to fetch ticket decisions"),
    }
}

fn check_string(what: &str, value: &str) -> Result<()> {
    if value.is_empty() {
        return Err(eyre!("{what} is empty"));
    }
    if value.len() > MAX_NAME_LEN {
        return Err(eyre!(
            "{what} is {} bytes long, at most {MAX_NAME_LEN} are allowed",
            value.len()
        ));
    }
    Ok(())
}

fn check_index(what: &str, index: i64, principals: usize) -> Result<u32> {
    u32::try_from(index)
        .ok()
        .filter(|&i| usize::try_from(i).is_ok_and(|i| i < principals))
        .ok_or_else(|| eyre!("{what} index {index} is out of range"))
}

/// Principals that never get tickets through authentik's decisions, as clients or services,
/// whatever a decision set says: the master key, ticket-granting and admin principals. The local
/// `krbtgt/REALM@REALM` is only ever a server, handled before this check.
fn is_reserved(principal: &str) -> bool {
    let name = principal
        .rsplit_once('@')
        .map_or(principal, |(name, _)| name);
    name == "K/M"
        || ["krbtgt/", "kadmin/", "kiprop/"]
            .iter()
            .any(|prefix| name.starts_with(prefix))
}

enum Client {
    User(u32),
    Machine,
}

/// A validated decision set, ready for lookups.
pub(crate) struct DecisionSet {
    version: String,
    computed_at_raw: String,
    computed_at: UtcDateTime,
    max_age: Duration,
    /// `@REALM`
    realm_suffix: String,
    /// `krbtgt/REALM@REALM`
    tgs: String,
    users: HashMap<String, u32>,
    eligible: Vec<bool>,
    machines: HashSet<String>,
    /// Registered services and their allowed users' indexes, sorted.
    services: HashMap<String, Vec<u32>>,
}

impl fmt::Debug for DecisionSet {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("DecisionSet")
            .field("version", &self.version)
            .field("computed_at", &self.computed_at_raw)
            .field("max_age", &self.max_age)
            .field("users", &self.users.len())
            .field("machines", &self.machines.len())
            .field("services", &self.services.len())
            .finish_non_exhaustive()
    }
}

impl DecisionSet {
    /// Validate a payload for `realm`. Any bad index or string rejects the whole payload.
    pub(crate) fn from_payload(payload: PolicyPayload, realm: &str) -> Result<Self> {
        check_string("version", &payload.version)?;
        check_string("computed_at", &payload.computed_at)?;
        let computed_at = OffsetDateTime::parse(&payload.computed_at, &Rfc3339)
            .map_err(|err| {
                eyre!(
                    "computed_at {:?} isn't RFC 3339: {err}",
                    payload.computed_at
                )
            })?
            .to_utc();
        if payload.max_age < 0 {
            return Err(eyre!("max_age {} is negative", payload.max_age));
        }

        let count = payload.principals.len();
        let mut users = HashMap::with_capacity(count);
        for (index, principal) in payload.principals.into_iter().enumerate() {
            check_string("principal", &principal)?;
            let index = u32::try_from(index).map_err(|_| eyre!("too many principals"))?;
            if users.insert(principal, index).is_some() {
                return Err(eyre!("duplicate principal at index {index}"));
            }
        }

        let mut eligible = vec![false; count];
        for index in payload.eligible {
            let index = check_index("eligible", index, count)?;
            if let Some(slot) = usize::try_from(index)
                .ok()
                .and_then(|i| eligible.get_mut(i))
            {
                *slot = true;
            }
        }

        let mut machines = HashSet::with_capacity(payload.machines.len());
        for machine in payload.machines {
            check_string("machine", &machine)?;
            machines.insert(machine);
        }

        let mut services = HashMap::with_capacity(payload.services.len());
        for service in payload.services {
            check_string("service principal", &service.principal)?;
            let mut allowed = service
                .allowed
                .into_iter()
                .map(|index| check_index("allowed", index, count))
                .collect::<Result<Vec<_>>>()?;
            allowed.sort_unstable();
            allowed.dedup();
            if services.insert(service.principal, allowed).is_some() {
                return Err(eyre!("duplicate service"));
            }
        }

        Ok(Self {
            version: payload.version,
            computed_at_raw: payload.computed_at,
            computed_at,
            max_age: Duration::seconds(payload.max_age),
            realm_suffix: format!("@{realm}"),
            tgs: format!("krbtgt/{realm}@{realm}"),
            users,
            eligible,
            machines,
            services,
        })
    }

    pub(crate) fn version(&self) -> &str {
        &self.version
    }

    pub(crate) fn computed_at(&self) -> &str {
        &self.computed_at_raw
    }

    /// Whether the decisions are too old to use at `now`.
    pub(crate) fn is_stale(&self, now: UtcDateTime) -> bool {
        now - self.computed_at > self.max_age
    }

    fn classify(&self, client: &str) -> Option<Client> {
        if !client.ends_with(&self.realm_suffix) || is_reserved(client) {
            return None;
        }
        // A user wins over a machine with the same name, as it's the stricter of the two
        if let Some(&index) = self.users.get(client) {
            let eligible = usize::try_from(index)
                .ok()
                .and_then(|i| self.eligible.get(i))
                .copied()
                .unwrap_or(false);
            return eligible.then_some(Client::User(index));
        }
        self.machines.contains(client).then_some(Client::Machine)
    }

    /// Decide whether `client` may get a ticket for `server` at `now`.
    ///
    /// AS and TGS requests follow the same rules: an AS request for a service directly is
    /// checked like the TGS request it replaces, and a TGS request for the realm's TGT
    /// (renewal, validation, forwarding) checks eligibility again like an AS request.
    pub(crate) fn decide(&self, client: &str, server: &str, now: UtcDateTime) -> Verdict {
        if self.is_stale(now) {
            return Verdict::Unavailable;
        }
        let Some(client) = self.classify(client) else {
            return Verdict::ClientNotEligible;
        };
        if server == self.tgs {
            return Verdict::Allow;
        }
        if !server.ends_with(&self.realm_suffix) || is_reserved(server) {
            return Verdict::ServiceDenied;
        }
        let Some(allowed) = self.services.get(server) else {
            return Verdict::ServiceDenied;
        };
        match client {
            Client::Machine => Verdict::Allow,
            Client::User(index) if allowed.binary_search(&index).is_ok() => Verdict::Allow,
            Client::User(_) => Verdict::ServiceDenied,
        }
    }
}

type Clock = Box<dyn Fn() -> UtcDateTime + Send + Sync>;

/// The decisions the outpost currently holds, shared between the refresh loop, which replaces
/// them, and the policy socket, which reads them. Reads are lock-free.
pub(crate) struct Decisions {
    current: ArcSwapOption<DecisionSet>,
    clock: Clock,
}

impl fmt::Debug for Decisions {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Decisions")
            .field("current", &self.current.load())
            .finish_non_exhaustive()
    }
}

impl Default for Decisions {
    fn default() -> Self {
        Self::with_clock(Box::new(UtcDateTime::now))
    }
}

impl Decisions {
    pub(crate) fn with_clock(clock: Clock) -> Self {
        Self {
            current: ArcSwapOption::empty(),
            clock,
        }
    }

    /// Decide a request with the current decisions. Denies until the first set arrives.
    pub(crate) fn decide(&self, client: &str, server: &str) -> Verdict {
        match self.current.load().as_deref() {
            Some(set) => set.decide(client, server, (self.clock)()),
            None => Verdict::Unavailable,
        }
    }

    pub(crate) fn current(&self) -> Option<Arc<DecisionSet>> {
        self.current.load_full()
    }

    pub(crate) fn replace(&self, set: DecisionSet) {
        self.current.store(Some(Arc::new(set)));
    }

    /// Take the result of a fetch: a valid new set replaces the current one; anything else
    /// (nothing published, a failed fetch, an invalid payload) keeps the current one, which
    /// then ages out by itself.
    pub(crate) fn apply_fetch(&self, fetched: Result<Option<PolicyPayload>>, realm: &str) {
        let payload = match fetched {
            Ok(Some(payload)) => payload,
            Ok(None) => {
                warn!(
                    "authentik has no ticket decisions for this realm yet, keeping the current ones"
                );
                return;
            }
            Err(err) => {
                warn!(
                    ?err,
                    "failed to fetch ticket decisions, keeping the current ones"
                );
                return;
            }
        };
        let set = match DecisionSet::from_payload(payload, realm) {
            Ok(set) => set,
            Err(err) => {
                warn!(
                    ?err,
                    "rejected invalid ticket decisions, keeping the current ones"
                );
                return;
            }
        };
        let previous = self.current();
        if previous.as_deref().map(DecisionSet::version) != Some(set.version()) {
            info!(
                version = set.version(),
                computed_at = set.computed_at(),
                "loaded ticket decisions"
            );
        }
        if set.is_stale((self.clock)()) {
            warn!(
                computed_at = set.computed_at(),
                "the ticket decisions from authentik are already stale, every ticket request is \
                 denied until authentik recomputes them"
            );
        }
        self.replace(set);
    }

    /// Heartbeat keys reporting which decisions the outpost holds.
    pub(crate) fn hello_args(&self) -> serde_json::Map<String, serde_json::Value> {
        let current = self.current();
        let mut args = serde_json::Map::new();
        args.insert(
            "kerberosPolicyVersion".to_owned(),
            current
                .as_deref()
                .map_or_default(|set| set.version().into()),
        );
        args.insert(
            "kerberosPolicyComputedAt".to_owned(),
            current
                .as_deref()
                .map_or_default(|set| set.computed_at().into()),
        );
        args
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use std::sync::{
        Arc,
        atomic::{AtomicI64, Ordering},
    };

    use eyre::eyre;
    use time::{UtcDateTime, macros::utc_datetime};

    use ak_client::{
        apis::{Error as ApiError, ResponseContent},
        models::KerberosPolicy,
    };

    use super::{DecisionSet, Decisions, PolicyPayload, Verdict, policy_response};

    pub(crate) const REALM: &str = "AUTHENTIK.TEST";
    /// `computed_at` of the fixtures
    pub(crate) const COMPUTED_AT: UtcDateTime = utc_datetime!(2026-12-17 10:00:00);

    pub(crate) fn fixture(name: &str) -> PolicyPayload {
        let json = match name {
            "contract" => include_str!("testdata/policy/contract.json"),
            "realm" => include_str!("testdata/policy/realm.json"),
            _ => panic!("no fixture {name}"),
        };
        serde_json::from_str(json).expect("valid fixture")
    }

    pub(crate) fn realm_set() -> DecisionSet {
        DecisionSet::from_payload(fixture("realm"), REALM).expect("valid decisions")
    }

    fn fresh() -> UtcDateTime {
        COMPUTED_AT + time::Duration::seconds(60)
    }

    fn p(name: &str) -> String {
        format!("{name}@{REALM}")
    }

    const TGS: &str = "krbtgt/AUTHENTIK.TEST@AUTHENTIK.TEST";
    const NFS: &str = "nfs/nfs.authentik.test@AUTHENTIK.TEST";
    const HOST: &str = "host/client.authentik.test@AUTHENTIK.TEST";

    #[test]
    fn contract_example_parses() {
        // The example from the contract, with its placeholders filled in
        let set = DecisionSet::from_payload(fixture("contract"), "REALM").expect("valid");
        assert_eq!(set.version(), "0".repeat(64));
        assert_eq!(set.computed_at(), "2026-12-17T10:00:00+00:00");
        let now = utc_datetime!(2026-12-17 10:01:00);
        assert_eq!(
            set.decide("alice@REALM", "krbtgt/REALM@REALM", now),
            Verdict::Allow
        );
        assert_eq!(
            set.decide("alice@REALM", "nfs/nfs.example@REALM", now),
            Verdict::Allow
        );
        assert_eq!(
            set.decide("bob@REALM", "nfs/nfs.example@REALM", now),
            Verdict::ServiceDenied
        );
        assert_eq!(
            set.decide("host/client.example@REALM", "nfs/nfs.example@REALM", now),
            Verdict::Allow
        );
    }

    /// Decision 5, row "AS for krbtgt/REALM": eligible users and registered service principals
    #[test]
    fn row_initial_tgt() {
        let set = realm_set();
        for (client, verdict) in [
            (p("alice"), Verdict::Allow),
            (p("bob"), Verdict::Allow),
            (HOST.to_owned(), Verdict::Allow),
            (NFS.to_owned(), Verdict::Allow),
            // In principals, not eligible (deactivated)
            (p("carol"), Verdict::ClientNotEligible),
            // Unmapped user
            (p("dave"), Verdict::ClientNotEligible),
            // Unregistered machine
            (
                "host/rogue.authentik.test@AUTHENTIK.TEST".to_owned(),
                Verdict::ClientNotEligible,
            ),
        ] {
            assert_eq!(set.decide(&client, TGS, fresh()), verdict, "{client}");
        }
    }

    /// Decision 5, rows "AS for any other server" and "TGS for a registered service, client is
    /// a user": both use the service's allow-list
    #[test]
    fn row_service_for_users() {
        let set = realm_set();
        assert_eq!(set.decide(&p("alice"), NFS, fresh()), Verdict::Allow);
        assert_eq!(set.decide(&p("bob"), NFS, fresh()), Verdict::ServiceDenied);
        // A registered service nobody is bound to
        assert_eq!(
            set.decide(&p("alice"), HOST, fresh()),
            Verdict::ServiceDenied
        );
        // Allowed, but no longer eligible: the client check comes first
        assert_eq!(
            set.decide(&p("carol"), NFS, fresh()),
            Verdict::ClientNotEligible
        );
    }

    /// Decision 5, row "TGS for krbtgt/REALM": renewal checks eligibility again
    #[test]
    fn row_tgt_renewal() {
        let set = realm_set();
        assert_eq!(set.decide(&p("alice"), TGS, fresh()), Verdict::Allow);
        assert_eq!(
            set.decide(&p("carol"), TGS, fresh()),
            Verdict::ClientNotEligible
        );
    }

    /// Decision 5, row "client is a registered service principal" (`rpc.gssd`)
    #[test]
    fn row_machine_credentials() {
        let set = realm_set();
        assert_eq!(set.decide(HOST, NFS, fresh()), Verdict::Allow);
        // Even to a service with an empty allow-list: machines aren't subject to user policy
        assert_eq!(set.decide(NFS, HOST, fresh()), Verdict::Allow);
        // But not to unregistered services
        assert_eq!(
            set.decide(HOST, "http/web.authentik.test@AUTHENTIK.TEST", fresh()),
            Verdict::ServiceDenied
        );
    }

    /// Decision 5, row "unregistered service, kadmin/*, kiprop/*, K/M, cross-realm krbtgt"
    #[test]
    fn row_denied_services() {
        let set = realm_set();
        for server in [
            "http/web.authentik.test@AUTHENTIK.TEST",
            "kadmin/admin@AUTHENTIK.TEST",
            "kadmin/changepw@AUTHENTIK.TEST",
            "kiprop/kdc.authentik.test@AUTHENTIK.TEST",
            "K/M@AUTHENTIK.TEST",
            "krbtgt/OTHER.TEST@AUTHENTIK.TEST",
            "krbtgt/AUTHENTIK.TEST@OTHER.TEST",
            "nfs/nfs.authentik.test@OTHER.TEST",
        ] {
            for client in [p("alice"), HOST.to_owned()] {
                assert_eq!(
                    set.decide(&client, server, fresh()),
                    Verdict::ServiceDenied,
                    "{client} -> {server}"
                );
            }
        }
    }

    /// Decision 5, row "client is K/M, krbtgt/*, kadmin/*, unregistered multi-component,
    /// unmapped single-component, or another realm's"
    #[test]
    fn row_denied_clients() {
        let set = realm_set();
        for client in [
            "K/M@AUTHENTIK.TEST",
            "krbtgt/AUTHENTIK.TEST@AUTHENTIK.TEST",
            "kadmin/admin@AUTHENTIK.TEST",
            "kiprop/kdc.authentik.test@AUTHENTIK.TEST",
            "host/rogue.authentik.test@AUTHENTIK.TEST",
            "dave@AUTHENTIK.TEST",
            "alice@OTHER.TEST",
        ] {
            for server in [TGS, NFS] {
                assert_eq!(
                    set.decide(client, server, fresh()),
                    Verdict::ClientNotEligible,
                    "{client} -> {server}"
                );
            }
        }
    }

    /// Reserved principals and other realms stay denied even if a decision set lists them
    #[test]
    fn reserved_and_foreign_principals_ignore_the_decision_set() {
        let mut payload = fixture("realm");
        payload.machines.extend([
            "kadmin/admin@AUTHENTIK.TEST".to_owned(),
            "K/M@AUTHENTIK.TEST".to_owned(),
            "krbtgt/AUTHENTIK.TEST@AUTHENTIK.TEST".to_owned(),
            "host/client.authentik.test@OTHER.TEST".to_owned(),
        ]);
        payload.principals.push("alice@OTHER.TEST".to_owned());
        let alice_other = i64::try_from(payload.principals.len() - 1).expect("index");
        payload.eligible.push(alice_other);
        payload.services.push(super::PolicyService {
            principal: "kadmin/admin@AUTHENTIK.TEST".to_owned(),
            allowed: vec![0],
        });
        let set = DecisionSet::from_payload(payload, REALM).expect("valid");
        for client in [
            "kadmin/admin@AUTHENTIK.TEST",
            "K/M@AUTHENTIK.TEST",
            "krbtgt/AUTHENTIK.TEST@AUTHENTIK.TEST",
            "host/client.authentik.test@OTHER.TEST",
            "alice@OTHER.TEST",
        ] {
            assert_eq!(
                set.decide(client, TGS, fresh()),
                Verdict::ClientNotEligible,
                "{client}"
            );
        }
        assert_eq!(
            set.decide(&p("alice"), "kadmin/admin@AUTHENTIK.TEST", fresh()),
            Verdict::ServiceDenied
        );
    }

    /// Names are compared byte for byte, as `krb5_unparse_name` prints them
    #[test]
    fn exact_string_matching() {
        let set = realm_set();
        for client in [
            "Alice@AUTHENTIK.TEST",
            "ALICE@AUTHENTIK.TEST",
            "alice@authentik.test",
            "alice@AUTHENTIK.TEST.",
            " alice@AUTHENTIK.TEST",
            "alice\\@AUTHENTIK.TEST@AUTHENTIK.TEST",
            "al\\/ice@AUTHENTIK.TEST",
            "alice",
            "",
        ] {
            assert_eq!(
                set.decide(client, TGS, fresh()),
                Verdict::ClientNotEligible,
                "{client:?}"
            );
        }
        for server in [
            "NFS/nfs.authentik.test@AUTHENTIK.TEST",
            "nfs/NFS.authentik.test@AUTHENTIK.TEST",
            "nfs/nfs.authentik.test.@AUTHENTIK.TEST",
            "nfs\\/nfs.authentik.test@AUTHENTIK.TEST",
            "nfs/nfs.authentik.test",
            "krbtgt/authentik.test@AUTHENTIK.TEST",
        ] {
            assert_eq!(
                set.decide(&p("alice"), server, fresh()),
                Verdict::ServiceDenied,
                "{server:?}"
            );
        }
    }

    #[test]
    fn staleness_boundaries() {
        // max_age is 1800 in the fixture
        let set = realm_set();
        let at = |offset: i64| COMPUTED_AT + time::Duration::seconds(offset);
        assert_eq!(set.decide(&p("alice"), NFS, at(1799)), Verdict::Allow);
        assert_eq!(set.decide(&p("alice"), NFS, at(1800)), Verdict::Allow);
        assert_eq!(set.decide(&p("alice"), NFS, at(1801)), Verdict::Unavailable);
        // Stale wins over every other answer
        assert_eq!(set.decide(&p("dave"), NFS, at(1801)), Verdict::Unavailable);
        assert_eq!(set.decide(HOST, TGS, at(1801)), Verdict::Unavailable);
    }

    fn clocked() -> (Decisions, Arc<AtomicI64>) {
        let now = Arc::new(AtomicI64::new(COMPUTED_AT.unix_timestamp()));
        let clock = Arc::clone(&now);
        let decisions = Decisions::with_clock(Box::new(move || {
            UtcDateTime::from_unix_timestamp(clock.load(Ordering::SeqCst)).expect("timestamp")
        }));
        (decisions, now)
    }

    #[test]
    fn store_denies_before_first_set_and_ages_out() {
        let (decisions, now) = clocked();
        assert_eq!(decisions.decide(&p("alice"), TGS), Verdict::Unavailable);
        assert_eq!(decisions.decide(HOST, NFS), Verdict::Unavailable);

        decisions.apply_fetch(Ok(Some(fixture("realm"))), REALM);
        now.store(COMPUTED_AT.unix_timestamp() + 1799, Ordering::SeqCst);
        assert_eq!(decisions.decide(&p("alice"), TGS), Verdict::Allow);
        now.store(COMPUTED_AT.unix_timestamp() + 1801, Ordering::SeqCst);
        assert_eq!(decisions.decide(&p("alice"), TGS), Verdict::Unavailable);
    }

    #[test]
    fn store_keeps_current_set_on_failure() {
        let (decisions, _now) = clocked();
        decisions.apply_fetch(Ok(Some(fixture("realm"))), REALM);
        let version = decisions.current().expect("set").version().to_owned();

        decisions.apply_fetch(Ok(None), REALM);
        decisions.apply_fetch(Err(eyre!("connection refused")), REALM);
        let mut invalid = fixture("realm");
        invalid.version = "next".to_owned();
        invalid.eligible.push(99);
        decisions.apply_fetch(Ok(Some(invalid)), REALM);
        assert_eq!(decisions.current().expect("set").version(), version);
        assert_eq!(decisions.decide(&p("alice"), NFS), Verdict::Allow);

        // A valid new set replaces it
        let mut next = fixture("realm");
        next.version = "next".to_owned();
        next.services[0].allowed = vec![1];
        decisions.apply_fetch(Ok(Some(next)), REALM);
        assert_eq!(decisions.current().expect("set").version(), "next");
        assert_eq!(decisions.decide(&p("alice"), NFS), Verdict::ServiceDenied);
        assert_eq!(decisions.decide(&p("bob"), NFS), Verdict::Allow);
    }

    #[test]
    fn hello_args() {
        let (decisions, _now) = clocked();
        assert_eq!(
            serde_json::Value::Object(decisions.hello_args()),
            serde_json::json!({"kerberosPolicyVersion": null, "kerberosPolicyComputedAt": null})
        );
        decisions.apply_fetch(Ok(Some(fixture("realm"))), REALM);
        assert_eq!(
            serde_json::Value::Object(decisions.hello_args()),
            serde_json::json!({
                "kerberosPolicyVersion": "a".repeat(64),
                "kerberosPolicyComputedAt": "2026-12-17T10:00:00Z",
            })
        );
    }

    fn rejects(what: &str, payload: PolicyPayload) {
        let _err = DecisionSet::from_payload(payload, REALM).expect_err(what);
    }

    #[test]
    fn rejects_bad_indexes() {
        for index in [-1, 4, 5, i64::from(u32::MAX), i64::MAX, i64::MIN] {
            let mut payload = fixture("realm");
            payload.eligible.push(index);
            rejects(&format!("eligible {index}"), payload);

            let mut payload = fixture("realm");
            payload.services[1].allowed.push(index);
            rejects(&format!("allowed {index}"), payload);
        }
    }

    #[test]
    fn rejects_bad_strings() {
        type Edit = fn(&mut PolicyPayload, String);
        let long = "a".repeat(super::MAX_NAME_LEN + 1);
        let edits: [(&str, Edit); 6] = [
            ("version", |p, s| p.version = s),
            ("computed_at", |p, s| p.computed_at = s),
            ("principal", |p, s| p.principals[1] = s),
            ("machine", |p, s| p.machines.push(s)),
            ("service", |p, s| p.services[0].principal = s),
            ("new service", |p, s| {
                p.services.push(super::PolicyService {
                    principal: s,
                    allowed: vec![],
                });
            }),
        ];
        for (what, edit) in edits {
            for value in [String::new(), long.clone()] {
                let mut payload = fixture("realm");
                edit(&mut payload, value.clone());
                rejects(&format!("{what} of length {}", value.len()), payload);
            }
        }
        // Exactly the limit is fine
        let mut payload = fixture("realm");
        payload.machines.push(format!(
            "{}@{REALM}",
            "h".repeat(super::MAX_NAME_LEN - REALM.len() - 1)
        ));
        DecisionSet::from_payload(payload, REALM).expect("1024 bytes is allowed");
    }

    #[test]
    fn rejects_other_malformed_payloads() {
        for computed_at in ["yesterday", "2026-12-17 10:00:00", "2026-12-17T10:00:00"] {
            let mut payload = fixture("realm");
            payload.computed_at = computed_at.to_owned();
            rejects(computed_at, payload);
        }
        let mut payload = fixture("realm");
        payload.max_age = -1;
        rejects("negative max_age", payload);

        let mut payload = fixture("realm");
        payload.principals.push(p("alice"));
        rejects("duplicate principal", payload);

        let mut payload = fixture("realm");
        payload.services.push(payload.services[0].clone());
        rejects("duplicate service", payload);

        // Not the contract's shape at all
        for json in [
            r#"{"version": "a"}"#,
            r#"{"version": "a", "computed_at": "2026-12-17T10:00:00Z", "max_age": "1800", "principals": [], "eligible": [], "machines": [], "services": []}"#,
            r#"{"version": "a", "computed_at": "2026-12-17T10:00:00Z", "max_age": 1800, "principals": [], "eligible": [0.5], "machines": [], "services": []}"#,
            r#"{"version": "a", "computed_at": "2026-12-17T10:00:00Z", "max_age": 1800, "principals": [1], "eligible": [], "machines": [], "services": []}"#,
        ] {
            let _err = serde_json::from_str::<PolicyPayload>(json).expect_err(json);
        }
    }

    #[test]
    fn empty_decisions_deny_users_but_not_the_shape() {
        let payload: PolicyPayload = serde_json::from_str(
            r#"{"version": "e", "computed_at": "2026-12-17T10:00:00Z", "max_age": 1800,
                "principals": [], "eligible": [], "machines": [], "services": []}"#,
        )
        .expect("valid");
        let set = DecisionSet::from_payload(payload, REALM).expect("valid");
        assert_eq!(
            set.decide(&p("alice"), TGS, fresh()),
            Verdict::ClientNotEligible
        );
    }

    fn generated(json: &str) -> KerberosPolicy {
        serde_json::from_str(json).expect("valid generated model")
    }

    #[test]
    fn converts_the_generated_model() {
        let policy = generated(include_str!("testdata/policy/realm.json"));
        let payload = policy_response(Ok(policy))
            .expect("converted")
            .expect("decisions");
        let expected = fixture("realm");
        // chrono renders UTC as +00:00 where the fixture says Z; everything else is unchanged
        assert_eq!(payload.computed_at, "2026-12-17T10:00:00+00:00");
        assert_eq!(
            PolicyPayload {
                computed_at: expected.computed_at.clone(),
                ..payload.clone()
            },
            expected
        );

        let set = DecisionSet::from_payload(payload, REALM).expect("valid decisions");
        assert_eq!(set.version(), "a".repeat(64));
        let at = |offset: i64| COMPUTED_AT + time::Duration::seconds(offset);
        assert_eq!(set.decide(&p("alice"), NFS, at(1799)), Verdict::Allow);
        assert_eq!(set.decide(&p("bob"), NFS, at(60)), Verdict::ServiceDenied);
        assert_eq!(set.decide(&p("alice"), NFS, at(1801)), Verdict::Unavailable);
    }

    /// `computed_at` keeps its offset and sub-second precision through the conversion, so
    /// staleness is measured from the same instant authentik meant
    #[test]
    fn converts_computed_at_with_offset_and_fraction() {
        let json = include_str!("testdata/policy/realm.json")
            .replace("2026-12-17T10:00:00Z", "2026-12-17T12:00:00.250+02:00");
        let payload = policy_response(Ok(generated(&json)))
            .expect("converted")
            .expect("decisions");
        assert_eq!(payload.computed_at, "2026-12-17T12:00:00.250+02:00");
        let set = DecisionSet::from_payload(payload, REALM).expect("valid decisions");
        let at = |millis: i64| COMPUTED_AT + time::Duration::milliseconds(millis);
        // 10:00:00.250Z plus max_age 1800s
        assert_eq!(set.decide(&p("alice"), NFS, at(1_800_250)), Verdict::Allow);
        assert_eq!(
            set.decide(&p("alice"), NFS, at(1_800_251)),
            Verdict::Unavailable
        );
        // Read as 12:00 UTC, the decisions would still be fresh here
        assert_eq!(
            set.decide(&p("alice"), NFS, at(3_600_000)),
            Verdict::Unavailable
        );
    }

    /// Generated indexes are unsigned, and the converted payload is validated like any other
    #[test]
    fn converted_payload_is_still_validated() {
        let json = include_str!("testdata/policy/realm.json")
            .replace(r#""eligible": [0, 1, 3]"#, r#""eligible": [0, 1, 4]"#);
        let payload = policy_response(Ok(generated(&json)))
            .expect("converted")
            .expect("decisions");
        let _err = DecisionSet::from_payload(payload, REALM).expect_err("index out of range");
    }

    fn response_error(
        status: reqwest::StatusCode,
        body: &str,
    ) -> ApiError<super::OutpostsKerberosPolicyRetrieveError> {
        ApiError::ResponseError(ResponseContent {
            status,
            content: body.to_owned(),
            entity: serde_json::from_str(body).ok(),
        })
    }

    #[test]
    fn no_decisions_yet_is_not_an_error() {
        let body = r#"{"detail": "No decisions have been computed yet."}"#;
        let response = response_error(reqwest::StatusCode::NOT_FOUND, body);
        assert!(matches!(policy_response(Err(response)), Ok(None)));
        // Whatever the body deserialized into, or didn't
        let response = ApiError::ResponseError(ResponseContent {
            status: reqwest::StatusCode::NOT_FOUND,
            content: "not json".to_owned(),
            entity: None,
        });
        assert!(matches!(policy_response(Err(response)), Ok(None)));
    }

    #[test]
    fn other_failures_are_errors() {
        for (status, body) in [
            (reqwest::StatusCode::FORBIDDEN, r#"{"detail": "forbidden"}"#),
            (
                reqwest::StatusCode::BAD_REQUEST,
                r#"{"non_field_errors": ["x"]}"#,
            ),
            (reqwest::StatusCode::INTERNAL_SERVER_ERROR, "oops"),
            (reqwest::StatusCode::OK, "{}"),
        ] {
            let _err = policy_response(Err(response_error(status, body)))
                .expect_err(&format!("{status} isn't an error"));
        }
        let serde = serde_json::from_str::<KerberosPolicy>("{}").expect_err("invalid");
        let _err = policy_response(Err(ApiError::Serde(serde))).expect_err("bad body");
    }
}
