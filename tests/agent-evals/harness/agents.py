"""Headless drivers for coding agents.

Each driver runs one turn of an agent CLI non-interactively in a trial workdir
and returns the agent's final message, its session ID (to resume the next
turn), usage, and the raw event stream. Adding an agent means adding a driver.

Phase 0 runs agents on the host. They are limited by their own permission
systems, not a container, and may still load some user-level configuration;
each driver records what it loaded so contamination is visible.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # nosec
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / ".tools"
SDK = "claude-agent-sdk==0.2.187"

# Answers an AskUserQuestion input with {"answers": {question: label}} or {"deny": reason}.
Ask = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass
class Turn:
    message: str
    session_id: str
    events: list[dict] = field(default_factory=list)
    stderr: str = ""
    exit_code: int = 0
    seconds: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    loaded: dict = field(default_factory=dict)


def _run(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout: float
) -> tuple[list[dict], str, int, float]:
    start = time.monotonic()
    try:
        proc = subprocess.run(  # nosec
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        stdout, stderr, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr, code = f"timeout after {timeout}s", 124
    events = []
    for raw in stdout.splitlines():
        line = raw.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return events, stderr, code, time.monotonic() - start


def claude_settings() -> str:
    """Per-run settings: sandboxed Bash, no auto-memory, no user CLAUDE.md.

    The macOS sandbox lets Bash run without prompts (comparable to Codex's
    workspace-write sandbox) while confining writes to the workdir; agents chain
    commands, which plain prefix allow-rules would deny.
    """
    return json.dumps(
        {
            "sandbox": {
                "enabled": True,
                "autoAllowBashIfSandboxed": True,
                "allowUnsandboxedCommands": False,
                "network": {
                    "allowLocalBinding": True,
                    "allowedDomains": ["localhost", "127.0.0.1"],
                },
            },
            "autoMemoryEnabled": False,
            "claudeMdExcludes": [str(Path.home() / ".claude" / "CLAUDE.md")],
        }
    )


class ClaudeCode:
    name = "claude-code"

    def __init__(self, model: str | None = None, binary: str | None = None):
        self.model = model
        self.binary = binary or shutil.which("claude") or "claude"

    def version(self) -> str:
        return subprocess.run(  # nosec
            [self.binary, "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()

    def cleanup(self, workdir: Path) -> None:
        """Remove the session logs Claude Code keeps under ~/.claude/projects for this workdir."""
        encoded = re.sub(r"[^a-zA-Z0-9]", "-", str(workdir.resolve()))
        project = Path.home() / ".claude" / "projects" / encoded
        if project.is_dir() and "ak-eval-" in encoded:
            shutil.rmtree(project, ignore_errors=True)

    def install_skills(self, workdir: Path, skills: list[Path]) -> None:
        target = workdir / ".claude" / "skills"
        for skill in skills:
            shutil.copytree(skill, target / skill.name, dirs_exist_ok=True)

    def turn(  # noqa: PLR0913 - mirrors Codex.turn
        self,
        workdir: Path,
        message: str,
        env: dict[str, str],
        session_id: str | None,
        allowed_tools: list[str],
        timeout: float,
        ask: Ask | None = None,
    ) -> Turn:
        """Run one turn through the Agent SDK (claude_turn.py), answering AskUserQuestion.

        Plain `claude -p` has no AskUserQuestion, so skills that use the native
        question UI would only ever be tested on their text fallback.
        """
        config = {
            "prompt": message,
            "cwd": str(workdir),
            "model": self.model,
            "resume": session_id,
            # Only project settings and skills; no user plugins, hooks or MCP servers.
            "allowed_tools": allowed_tools,
            "settings": claude_settings(),
            "cli_path": self.binary,
            "env": {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
        }
        uv = shutil.which("uv") or "uv"
        cmd = [
            uv,
            "run",
            "--quiet",
            "--no-project",
            "--with",
            SDK,
            "python",
            str(HERE / "claude_turn.py"),
        ]
        start = time.monotonic()
        proc = subprocess.Popen(  # noqa: S603 - fixed argv # nosec
            cmd,
            cwd=workdir,
            env={**env, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if not (proc.stdin and proc.stdout and proc.stderr):
            raise RuntimeError("turn runner started without pipes")
        stderr_lines: list[str] = []
        threading.Thread(target=lambda: stderr_lines.extend(proc.stderr), daemon=True).start()
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        events: list[dict] = []
        try:
            proc.stdin.write(json.dumps(config) + "\n")
            proc.stdin.flush()
            for raw in proc.stdout:
                try:
                    line = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if "event" in line:
                    events.append(line["event"])
                elif "ask" in line:
                    events.append({"type": "ask", "input": line["ask"]})
                    reply = ask(line["ask"]) if ask else {"deny": "Nobody is available to answer."}
                    events.append({"type": "ask_reply", **reply})
                    proc.stdin.write(json.dumps(reply) + "\n")
                    proc.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            code = proc.wait()
            timer.cancel()
        timed_out = time.monotonic() - start >= timeout
        stderr = "".join(stderr_lines) + (f"\ntimeout after {timeout}s" if timed_out else "")
        turn = Turn(
            message="",
            session_id=session_id or "",
            events=events,
            stderr=stderr[-4000:],
            exit_code=124 if timed_out else code,
            seconds=time.monotonic() - start,
        )
        for ev in events:
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                turn.session_id = ev.get("session_id", turn.session_id)
                turn.loaded = {
                    k: ev.get(k)
                    for k in (
                        "model",
                        "skills",
                        "slash_commands",
                        "mcp_servers",
                        "tools",
                        "plugins",
                    )
                    if k in ev
                }
            if ev.get("type") == "result":
                turn.message = ev.get("result") or ""
                turn.session_id = ev.get("session_id", turn.session_id)
                turn.cost_usd = ev.get("total_cost_usd")
                usage = ev.get("usage") or {}
                turn.input_tokens = (
                    int(usage.get("input_tokens", 0))
                    + int(usage.get("cache_read_input_tokens", 0))
                    + int(usage.get("cache_creation_input_tokens", 0))
                )
                turn.output_tokens = int(usage.get("output_tokens", 0))
        return turn


class Codex:
    name = "codex"

    def __init__(self, model: str | None = None, binary: str | None = None):
        self.model = model
        self.binary = binary or str(TOOLS / "node_modules" / ".bin" / "codex")

    def version(self) -> str:
        return subprocess.run(  # nosec
            [self.binary, "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()

    def install_skills(self, workdir: Path, skills: list[Path]) -> None:
        target = workdir / ".agents" / "skills"
        for skill in skills:
            shutil.copytree(skill, target / skill.name, dirs_exist_ok=True)

    def _home(self, workdir: Path) -> Path:
        """A private CODEX_HOME: the user's auth only, none of their config or skills."""
        home = workdir.parent / "codex-home"
        home.mkdir(exist_ok=True)
        auth = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
        if auth.exists() and not (home / "auth.json").exists():
            shutil.copy(auth, home / "auth.json")
            (home / "auth.json").chmod(0o600)
        return home

    def turn(
        self,
        workdir: Path,
        message: str,
        env: dict[str, str],
        session_id: str | None,
        allowed_tools: list[str],
        timeout: float,
        ask: Ask | None = None,  # noqa: ARG002 - codex exec has no question tool
    ) -> Turn:
        env = {**env, "CODEX_HOME": str(self._home(workdir))}
        common = [
            "--json",
            "--skip-git-repo-check",
            "--ignore-user-config",
            # `exec resume` has no -s flag; the config key works for both.
            "-c",
            'sandbox_mode="workspace-write"',
            "-c",
            "sandbox_workspace_write.network_access=true",
            # Codex strips *TOKEN*/*KEY* variables from shells by default; the agent
            # needs AUTHENTIK_TOKEN.
            "-c",
            "shell_environment_policy.ignore_default_excludes=true",
        ]
        if self.model:
            common += ["-m", self.model]
        if session_id:
            cmd = [self.binary, "exec", "resume", *common, session_id, message]
        else:
            cmd = [self.binary, "exec", *common, "-C", str(workdir), message]
        events, stderr, code, seconds = _run(cmd, workdir, env, timeout)
        turn = Turn(
            message="",
            session_id=session_id or "",
            events=events,
            stderr=stderr[-4000:],
            exit_code=code,
            seconds=seconds,
        )
        for ev in events:
            if ev.get("type") == "thread.started":
                turn.session_id = ev.get("thread_id", turn.session_id)
            item = ev.get("item") or {}
            if ev.get("type") == "item.completed" and item.get("type") == "agent_message":
                turn.message = item.get("text", "")
            if ev.get("type") == "turn.completed":
                usage = ev.get("usage") or {}
                turn.input_tokens += int(usage.get("input_tokens", 0))
                turn.output_tokens += int(usage.get("output_tokens", 0))
        return turn


DRIVERS = {"claude-code": ClaudeCode, "codex": Codex}
