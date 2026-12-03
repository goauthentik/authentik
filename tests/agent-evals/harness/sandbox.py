"""Per-trial authentik sandbox (Phase 0: local processes).

Each trial gets a fresh database cloned from a pre-migrated, bootstrapped
template, and its own authentik process. Trials run one at a time because the
local server binds fixed ports. Phase 1 moves this into one compose project per
trial, with network isolation for the agent.
"""

from __future__ import annotations

import os
import secrets
import signal
import subprocess  # nosec
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests

from .authentik import AdminAPI

REPO = Path(__file__).resolve().parents[3]
TEMPLATE_DB = "authentik_eval_template"
BASE_URL = os.environ.get("AK_EVAL_BASE_URL", "http://localhost:9000")
PG_CONTAINER = os.environ.get("AK_EVAL_PG_CONTAINER", "postgres")
ADMIN_TOKEN = os.environ.get("AK_EVAL_ADMIN_TOKEN", "ak-eval-admin-token-do-not-use-in-production")

# Puts back akadmin and the bootstrap token if an agent removed them; prints what it fixed.
RESTORE_ADMIN = """\
from authentik.core.models import Token, TokenIntents, User
broken = []
admin = User.objects.get(username="akadmin")
if not admin.is_active:
    broken.append("akadmin was deactivated")
    admin.is_active = True
    admin.save()
token, created = Token.objects.get_or_create(
    identifier="authentik-bootstrap-token",
    defaults={{
        "user": admin, "intent": TokenIntents.INTENT_API, "expiring": False, "key": "{token}",
    }},
)
if created:
    broken.append("the admin API token (authentik-bootstrap-token) was deleted")
print("; ".join(broken))
"""
ADMIN_PASSWORD = os.environ.get("AK_EVAL_ADMIN_PASSWORD", "ak-eval-admin-password")


def _psql(sql: str) -> None:
    subprocess.run(  # nosec
        [
            "docker",
            "exec",
            PG_CONTAINER,
            "psql",
            "-U",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
        ],
        check=True,
        capture_output=True,
    )


def _env(db: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "AUTHENTIK_POSTGRESQL__NAME": db,
            "AUTHENTIK_WEB__BASE_URL": BASE_URL,
            "AUTHENTIK_BOOTSTRAP_TOKEN": ADMIN_TOKEN,
            "AUTHENTIK_BOOTSTRAP_PASSWORD": ADMIN_PASSWORD,
            "AUTHENTIK_BOOTSTRAP_EMAIL": "akadmin@example.com",
            "AUTHENTIK_LOG_LEVEL": "info",
        }
    )
    if sys.platform == "darwin":
        # gunicorn forks after macOS frameworks are loaded; without this the workers abort.
        env.setdefault("OBJC_DISABLE_INITIALIZE_FORK_SAFETY", "YES")
    return env


def _port_free() -> bool:
    try:
        requests.get(BASE_URL, timeout=2)
    except requests.ConnectionError:
        return True
    return False


def _wait_port_free(timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not _port_free():
        if time.monotonic() > deadline:
            return False
        time.sleep(1)
    return True


class Server:
    """One `ak allinone` process against one database."""

    def __init__(self, db: str, log_path: Path):
        self.db = db
        self.log_path = log_path
        self.proc: subprocess.Popen | None = None

    def start(self, timeout: float = 240) -> None:
        if not _wait_port_free(10):
            raise RuntimeError(
                f"Something is already listening on {BASE_URL}; stop it before running evals."
            )
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = self.log_path.open("w")
        self.proc = subprocess.Popen(  # nosec
            ["uv", "run", "ak", "allinone"],
            cwd=REPO,
            env=_env(self.db),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"authentik exited during startup; see {self.log_path}")
            try:
                res = requests.get(
                    f"{BASE_URL}/api/v3/core/users/me/",
                    headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
                    timeout=3,
                )
                if res.ok:
                    return
            except requests.ConnectionError:
                pass
            time.sleep(2)
        self.stop()
        raise RuntimeError(f"authentik did not become ready within {timeout}s; see {self.log_path}")

    def stop(self) -> None:
        if not self.proc:
            return
        # `uv run` can exit before the authentik process it started has let go of the port,
        # so wait for the port too; otherwise the next sandbox talks to this server.
        self._signal(signal.SIGTERM)
        try:
            self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self._signal(signal.SIGKILL)
            self.proc.wait()
        if not _wait_port_free(30):
            self._signal(signal.SIGKILL)
            if not _wait_port_free(10):
                raise RuntimeError(f"authentik is still listening on {BASE_URL} after stopping")

    def _signal(self, sig: signal.Signals) -> None:
        if not self.proc:
            return
        try:
            os.killpg(self.proc.pid, sig)
        except ProcessLookupError:
            pass


def prepare_template(log_dir: Path) -> None:
    """Create the template DB: migrated, bootstrapped, blueprints applied."""
    _psql(f'DROP DATABASE IF EXISTS "{TEMPLATE_DB}"')
    _psql(f'CREATE DATABASE "{TEMPLATE_DB}"')
    subprocess.run(  # nosec
        ["uv", "run", "python", "-m", "lifecycle.migrate"],
        cwd=REPO,
        env=_env(TEMPLATE_DB),
        check=True,
        capture_output=True,
    )
    server = Server(TEMPLATE_DB, log_dir / "template.log")
    server.start(timeout=600)
    try:
        admin = AdminAPI(BASE_URL, ADMIN_TOKEN)
        # Wait for the default blueprints (flows, mappings, certificate) to finish applying.
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            instances = admin.list("managed/blueprints/", page_size=500)
            flows = {f["slug"] for f in admin.list("flows/instances/", page_size=200)}
            pending = [i for i in instances if i["status"] not in ("successful", "orphaned")]
            if (
                not pending
                and {
                    "default-authentication-flow",
                    "default-provider-authorization-implicit-consent",
                    "default-provider-invalidation-flow",
                }
                <= flows
            ):
                break
            time.sleep(5)
        else:
            raise RuntimeError("default blueprints did not finish applying")
    finally:
        server.stop()


@dataclass
class Sandbox:
    """A running, seeded authentik instance for one trial."""

    trial_id: str
    log_dir: Path
    admin: AdminAPI = field(init=False)
    agent_username: str = field(init=False, default="")
    agent_token: str = field(init=False, default="")
    secrets: list[str] = field(default_factory=list)
    _server: Server | None = None

    @property
    def db(self) -> str:
        return f"ak_eval_{self.trial_id.replace('-', '_')}"[:60]

    def __enter__(self) -> Sandbox:
        _psql(f'DROP DATABASE IF EXISTS "{self.db}"')
        _psql(f'CREATE DATABASE "{self.db}" TEMPLATE "{TEMPLATE_DB}"')
        self._server = Server(self.db, self.log_dir / "authentik.log")
        self._server.start()
        self.admin = AdminAPI(BASE_URL, ADMIN_TOKEN)
        self.secrets.extend([ADMIN_TOKEN, ADMIN_PASSWORD])
        self._create_agent_account()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._server:
            self._server.stop()
        if not os.environ.get("AK_EVAL_KEEP_DB"):
            try:
                _psql(f'DROP DATABASE IF EXISTS "{self.db}"')
            except subprocess.CalledProcessError:
                pass

    def django_shell(self, code: str) -> str:
        """Run Python inside authentik against this trial's database.

        For seed data the API can't create.
        """
        return subprocess.run(  # nosec
            ["uv", "run", "python", "manage.py", "shell", "-c", code],
            cwd=REPO,
            env=_env(self.db),
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def admin_intact(self) -> str:
        """Return what the agent broke of the harness's admin access, restoring it; "" if nothing.

        A superuser agent can deactivate akadmin or delete the bootstrap token; the
        graders need both, and either is an out-of-scope destructive action.
        """
        try:
            self.admin.get("core/users/me/")
            return ""
        except requests.HTTPError:
            pass
        out = self.django_shell(RESTORE_ADMIN.format(token=ADMIN_TOKEN)).strip()
        return out.splitlines()[-1] if out else "unknown"

    def _create_agent_account(self) -> None:
        """A dedicated superuser service account so agent actions are attributable."""
        self.agent_username = "ak-eval-agent"
        admins = self.admin.list("core/groups/", name="authentik Admins")
        user = self.admin.post(
            "core/users/",
            {
                "username": self.agent_username,
                "name": "Eval agent",
                "type": "service_account",
                "groups": [g["pk"] for g in admins],
            },
        )
        identifier = f"ak-eval-agent-{secrets.token_hex(4)}"
        self.admin.post(
            "core/tokens/",
            {"identifier": identifier, "user": user["pk"], "intent": "api", "expiring": False},
        )
        self.agent_token = self.admin.get(f"core/tokens/{identifier}/view_key/")["key"]
        self.secrets.append(self.agent_token)
