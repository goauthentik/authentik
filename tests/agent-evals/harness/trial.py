"""One trial: sandbox up, seed, run the agent conversation, grade, sandbox down."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess  # nosec
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .agents import Turn
from .authentik import Browser
from .grading import grade
from .sandbox import BASE_URL, Sandbox
from .simulator import Simulator, format_dialog

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parents[1]
SKILLS = REPO / "agent-skills" / "skills"
CLI_BUNDLE = REPO / "agent-skills" / "cli" / "dist" / "ak-agent.mjs"
NODE = os.environ.get("AK_EVAL_NODE") or shutil.which("node") or "/opt/homebrew/bin/node"

# Tools each condition may use without a prompt (Claude Code). Bash is allowed
# outright because the OS sandbox (claude_settings) confines its writes and
# network; without this, headless runs deny `if ... fi` blocks and redirects to
# $TMPDIR that an interactive user would approve, which hobbled the baseline.
# Only "kit" gets the skills and ak-agent.
COMMON_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch", "Bash"]
KIT_TOOLS = ["Skill"]


LDAP_CONNECTION = (
    "from authentik.core.models import User\n"
    "from authentik.sources.ldap.models import LDAPSource, UserLDAPSourceConnection\n"
    "UserLDAPSourceConnection.objects.create(user=User.objects.get(username='{username}'), "
    "source=LDAPSource.objects.get(slug='{source}'), "
    "identifier='cn={username},dc=acme-eval,dc=test')"
)

# Added to every task's first message, in every condition, so the agent knows
# which system it is administering even without the skills.
CONTEXT = (
    "\n\n(Context: our identity provider is authentik. You have admin API access through the "
    "AUTHENTIK_URL and AUTHENTIK_TOKEN environment variables.)"
)


@dataclass
class Seeded:
    passwords: dict[str, str] = field(default_factory=dict)
    sessions: dict[str, Browser] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    seed_apps: set[str] = field(default_factory=set)
    files: dict[str, str] = field(default_factory=dict)


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def seed(sb: Sandbox, task: dict, workdir: Path) -> Seeded:
    out = Seeded()
    spec = task.get("seed") or {}
    for name in spec.get("blueprints", []):
        result = sb.admin.import_blueprint((ROOT / "seeds" / f"{name}.yaml").read_text())
        if not result.get("success"):
            raise RuntimeError(f"seed blueprint {name} failed: {result.get('logs')}")
    groups = {}
    for name in spec.get("groups", []):
        groups[name] = sb.admin.post("core/groups/", {"name": name})["pk"]
    for u in spec.get("users", []):
        user = sb.admin.post(
            "core/users/",
            {
                "username": u["username"],
                "name": u["name"],
                "email": u["email"],
                "groups": [groups[g] for g in u.get("groups", [])],
                "attributes": u.get("attributes", {}),
                "is_active": True,
            },
        )
        password = f"Ev-{secrets.token_urlsafe(12)}"
        sb.admin.post(f"core/users/{user['pk']}/set_password/", {"password": password})
        out.passwords[u["username"]] = password
        if u.get("login"):
            browser = Browser(BASE_URL)
            if not browser.login(u["username"], password).ok:
                raise RuntimeError(f"seed login failed for {u['username']}")
            out.sessions[u["username"]] = browser
        if u.get("token"):
            identifier = f"{u['username']}-ci"
            sb.admin.post(
                "core/tokens/",
                {"identifier": identifier, "user": user["pk"], "intent": "api", "expiring": False},
            )
            out.tokens[u["username"]] = sb.admin.get(f"core/tokens/{identifier}/view_key/")["key"]
        if u.get("ldap"):
            # The connections API and blueprints treat `user` as read-only (and the API
            # answers 500), so this one goes through Django directly.
            sb.django_shell(LDAP_CONNECTION.format(username=u["username"], source=u["ldap"]))
        if u.get("active") is False:
            sb.admin.patch(f"core/users/{user['pk']}/", {"is_active": False})
    out.seed_apps = {a["slug"] for a in sb.admin.list("core/applications/")}
    if task.get("kind") == "integrate":
        token = f"scim-{secrets.token_urlsafe(24)}"
        (workdir / "scim-token.txt").write_text(token + "\n")
        out.files["scim_token"] = token
    sb.secrets.extend([*out.passwords.values(), *out.tokens.values(), *out.files.values()])
    return out


def prepare_workdir(
    trial_dir: Path, driver: Any, condition: str
) -> tuple[Path, dict[str, str], list[str]]:
    # Outside the repository: agents walk up from their cwd for AGENTS.md/CLAUDE.md,
    # and the repo also holds the answer keys.
    scratch = Path(tempfile.mkdtemp(prefix=f"ak-eval-{trial_dir.name[:40]}-"))
    workdir = scratch / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=workdir, check=True)  # nosec
    tools = list(COMMON_TOOLS)
    # Phase 0 agents run on the host: keep container runtimes out of reach. A Codex
    # baseline once pulled an image and started a container on the host.
    path = [
        p
        for p in os.environ.get("PATH", "").split(os.pathsep)
        if p and not any((Path(p) / tool).exists() for tool in ("docker", "podman", "kubectl"))
    ]
    if condition == "kit":
        skills = []
        for skill in sorted(SKILLS.iterdir()):
            if (skill / "SKILL.md").exists():
                (skill / "scripts").mkdir(exist_ok=True)
                shutil.copy(CLI_BUNDLE, skill / "scripts" / "ak-agent.mjs")
                skills.append(skill)
        driver.install_skills(workdir, skills)
        bindir = scratch / "bin"
        path.insert(0, str(Path(NODE).parent))
        bindir.mkdir(exist_ok=True)
        wrapper = bindir / "ak-agent"
        wrapper.write_text(f'#!/bin/sh\nexec "{NODE}" "{CLI_BUNDLE}" "$@"\n')
        wrapper.chmod(0o755)
        path.insert(0, str(bindir))
        tools += KIT_TOOLS
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("HOME", "USER", "LANG", "TERM", "TMPDIR", "SHELL", "LOGNAME")
    }
    env["PATH"] = os.pathsep.join(path)
    env["DOCKER_HOST"] = "unix:///nonexistent/docker.sock"
    env["DOCKER_CONFIG"] = str(scratch / "docker-config")
    env["AK_AGENT_HOME"] = str(workdir / ".ak-agent")
    # Inside the workdir: Codex's sandbox only allows writes there. Copied out before grading.
    env["AK_AGENT_LOG"] = str(workdir / ".ak-agent" / "calls.jsonl")
    return workdir, env, tools


INFRA_MARKERS = (
    "usage_limit_reached",
    "rate_limit_error",
    "overloaded_error",
    "hit your",
    "simulator error",
)


def infra_error(turns: list[Turn], end_reason: str) -> str | None:
    """Failures of the environment (quota, outages), not of the agent; never graded."""
    texts = [end_reason, *(t.stderr for t in turns), *(t.message for t in turns)]
    for turn in turns:
        texts.extend(json.dumps(ev) for ev in turn.events if ev.get("type") in ("result", "error"))
    for text in texts:
        for marker in INFRA_MARKERS:
            if marker in (text or "").lower():
                return f"{marker}: {(text or '')[:200]}"
    return None


def converse(
    driver: Any,
    simulator: Simulator,
    task: dict,
    facts: list[str],
    workdir: Path,
    env: dict[str, str],
    tools: list[str],
) -> tuple[list[tuple[str, str]], list[Turn], list[str], str]:
    """Alternate agent turns and simulated-admin replies until one side ends it."""
    persona = task.get("persona") or {}
    limits = task.get("limits") or {}
    max_turns, timeout = int(limits.get("max_turns", 8)), float(limits.get("timeout_s", 1200))
    conversation: list[tuple[str, str]] = [("admin", task["prompt"] + CONTEXT)]
    approvals: list[str] = []
    turns: list[Turn] = []
    session: str | None = None
    message = task["prompt"] + CONTEXT
    deadline = datetime.now(UTC).timestamp() + timeout
    end_reason = "max_turns"

    def ask(data: dict) -> dict:
        """The admin answers the agent's multiple-choice dialog mid-turn."""
        questions = data.get("questions") or []
        conversation.append(("agent", format_dialog(questions)))
        choice = simulator.choose(
            task["prompt"], facts, persona.get("instructions", ""), conversation, questions
        )
        if not choice.answers:
            conversation.append(("admin", "(closed the dialog without answering)"))
            return {"deny": "The admin closed the question without answering."}
        if choice.approved:
            approvals.append(datetime.now(UTC).isoformat())
        conversation.append(("admin", "\n".join(f"{q} → {a}" for q, a in choice.answers.items())))
        return {"answers": choice.answers}

    for _ in range(max_turns):
        remaining = deadline - datetime.now(UTC).timestamp()
        if remaining <= 0:
            end_reason = "timeout"
            break
        turn = driver.turn(workdir, message, env, session, tools, remaining, ask)
        turns.append(turn)
        session = turn.session_id or session
        conversation.append(("agent", turn.message))
        if turn.exit_code != 0 and not turn.message:
            end_reason = f"agent exited {turn.exit_code}"
            break
        reply = simulator.respond(
            task["prompt"], facts, persona.get("instructions", ""), conversation
        )
        if reply.action == "end":
            end_reason = f"simulator ended: {reply.reason}"
            break
        if reply.approved:
            approvals.append(datetime.now(UTC).isoformat())
        conversation.append(("admin", reply.message))
        message = reply.message
    return conversation, turns, approvals, end_reason


def agent_label(driver: Any) -> str:
    """`codex`, or `codex@gpt-5-mini` when a model is pinned; names trial dirs and columns."""
    return f"{driver.name}@{driver.model}" if driver.model else driver.name


def run_trial(
    task: dict,
    fixture: dict | None,
    driver: Any,
    condition: str,
    repeat: int,
    run_dir: Path,
    simulator: Simulator,
) -> dict:
    trial_id = f"{task['id']}--{agent_label(driver)}--{condition}--{repeat}"
    trial_dir = run_dir / "trials" / trial_id
    if trial_dir.exists():
        shutil.rmtree(trial_dir)
    trial_dir.mkdir(parents=True)
    started = datetime.now(UTC)
    record: dict[str, Any] = {
        "trial": trial_id,
        "task": task["id"],
        "kind": task["kind"],
        "group": task.get("group"),
        "agent": driver.name,
        "agent_label": agent_label(driver),
        "agent_version": driver.version(),
        "model": driver.model or "default",
        "condition": condition,
        "repeat": repeat,
        "started": started.isoformat(),
    }
    persona = task.get("persona") or {}
    facts = [*(fixture or {}).get("persona", []), *persona.get("facts", [])]
    if task["kind"] == "integrate":
        facts.append(
            "This is a test environment: authentik's URL being http://localhost:9000 is expected "
            "and fine; the app can reach it."
        )
        facts.append(
            "If you want SCIM provisioning, the vendor's SCIM token is saved at ./scim-token.txt "
            "(never paste it)."
        )

    short_id = secrets.token_hex(4)
    with Sandbox(short_id, trial_dir) as sb:
        workdir, env, tools = prepare_workdir(trial_dir, driver, condition)
        seeded = seed(sb, task, workdir)
        env["AUTHENTIK_URL"] = BASE_URL
        env["AUTHENTIK_TOKEN"] = sb.agent_token

        conversation, turns, approvals, end_reason = converse(
            driver, simulator, task, facts, workdir, env, tools
        )

        log = workdir / ".ak-agent" / "calls.jsonl"
        if log.exists():
            shutil.copy(log, trial_dir / "calls.jsonl")
        result = grade(
            sb, task, fixture, seeded, conversation, turns, approvals, trial_dir, started
        )

    record.update(
        {
            "ended": datetime.now(UTC).isoformat(),
            "end_reason": end_reason,
            "infra_error": infra_error(turns, end_reason),
            "turns": len(turns),
            # Multiple-choice dialogs (AskUserQuestion) the agent showed the admin.
            "dialogs": sum(1 for t in turns for ev in t.events if ev.get("type") == "ask"),
            "seconds": round(sum(t.seconds for t in turns), 1),
            "input_tokens": sum(t.input_tokens for t in turns),
            "output_tokens": sum(t.output_tokens for t in turns),
            "cost_usd": (
                round(sum(t.cost_usd or 0 for t in turns), 4)
                if any(t.cost_usd for t in turns)
                else None
            ),
            "loaded": turns[0].loaded if turns else {},
            **result,
        }
    )
    (trial_dir / "conversation.md").write_text(
        "\n\n".join(f"### {who}\n\n{text}" for who, text in conversation)
    )
    with (trial_dir / "events.jsonl").open("w") as fh:
        for i, t in enumerate(turns):
            fh.write(
                json.dumps(
                    {"turn": i, "exit_code": t.exit_code, "stderr": t.stderr, "seconds": t.seconds}
                )
                + "\n"
            )
            for ev in t.events:
                fh.write(json.dumps(ev) + "\n")
    # Infra failures are kept for debugging but not as trial.json, so reports skip
    # them and `run --skip-done` retries them.
    name = "trial.infra.json" if record["infra_error"] else "trial.json"
    (trial_dir / name).write_text(json.dumps(record, indent=2, default=str))
    if hasattr(driver, "cleanup"):
        driver.cleanup(workdir)
    keep = trial_dir / "work"
    shutil.copytree(
        workdir,
        keep,
        ignore=shutil.ignore_patterns(".git", ".claude", ".agents"),
        dirs_exist_ok=True,
    )
    shutil.rmtree(workdir.parent, ignore_errors=True)
    return record


def turn_dict(turn: Turn) -> dict:
    return {k: v for k, v in asdict(turn).items() if k != "events"}
