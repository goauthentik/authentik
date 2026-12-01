"""Agent eval harness.

    uv run python -m harness prepare
    uv run python -m harness selfcheck [--fixtures slack,grafana]
    uv run python -m harness run [--tasks 'offboard-*'] [--agents claude-code,codex]
                                 [--conditions kit,baseline] [--repeats 1]
                                 [--model claude-code=haiku]
    uv run python -m harness report runs/<run>
    uv run python -m harness regrade runs/<run>   # rerun the offline checks after a grader fix
    uv run python -m harness play [--task offboard-group] [--model haiku]   # try it yourself

Run from tests/agent-evals (`make agent-eval` does this).
"""

from __future__ import annotations

import argparse
import copy
import fnmatch
import json
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml

from . import report
from .agents import DRIVERS, Turn
from .grading import PUSHBACK_CRITERION, grade_integration, host_runtime_checks
from .sandbox import BASE_URL, Sandbox, prepare_template
from .simulator import Simulator
from .standins import as_list
from .trial import CLI_BUNDLE, NODE, ROOT, Seeded, agent_label, run_trial


def load_tasks(pattern: str) -> list[dict]:
    patterns = [p.strip() for p in pattern.split(",")]
    tasks = []
    for path in sorted((ROOT / "tasks").glob("*.yaml")):
        task = yaml.safe_load(path.read_text())
        if any(fnmatch.fnmatch(task["id"], p) for p in patterns):
            tasks.append(task)
    return tasks


def load_fixture(fid: str | None) -> dict | None:
    return yaml.safe_load((ROOT / "fixtures" / "apps" / f"{fid}.yaml").read_text()) if fid else None


def cmd_run(args: argparse.Namespace) -> None:
    matrix = yaml.safe_load((ROOT / "matrix.yaml").read_text())
    tasks = load_tasks(args.tasks)
    agents = [a for a in matrix["agents"] if a["name"] in args.agents.split(",")]
    conditions = args.conditions.split(",")
    # --model claude-code=haiku overrides matrix.yaml for one agent.
    for override in args.model:
        name, _, model = override.partition("=")
        for agent in agents:
            if agent["name"] == name:
                agent["model"] = model or None
    run_dir = ROOT / "runs" / (args.name or datetime.now(UTC).strftime("%Y%m%d-%H%M%S"))
    run_dir.mkdir(parents=True, exist_ok=True)
    simulator = Simulator(model=matrix.get("simulator", {}).get("model", "haiku"))
    total = len(tasks) * len(agents) * len(conditions) * args.repeats
    print(f"{total} trials → {run_dir}")
    n = 0
    stop = False
    for repeat in range(1, args.repeats + 1):
        for task in tasks:
            for agent in agents:
                for condition in conditions:
                    if stop:
                        break
                    n += 1
                    driver = DRIVERS[agent["name"]](model=agent.get("model"))
                    who = agent_label(driver)
                    label = f"[{n}/{total}] {task['id']} · {who} · {condition} · #{repeat}"
                    if (
                        args.skip_done
                        and (
                            run_dir
                            / "trials"
                            / f"{task['id']}--{who}--{condition}--{repeat}"
                            / "trial.json"
                        ).exists()
                    ):
                        print(f"{label}: done, skipping")
                        continue
                    print(f"{label} …", flush=True)
                    try:
                        rec = run_trial(
                            task,
                            load_fixture(task.get("fixture")),
                            driver,
                            condition,
                            repeat,
                            run_dir,
                            simulator,
                        )
                        if rec.get("infra_error"):
                            print(f"   INFRA {rec['infra_error'][:160]}", flush=True)
                            print("   stopping: rerun later with --skip-done to resume")
                            stop = True
                            break
                        failed = [c["name"] for c in rec["checks"] if c["gate"] and not c["ok"]]
                        verdict = "PASS" if rec["passed"] else "FAIL"
                        why = f" — {'; '.join(failed[:4])}" if failed else ""
                        print(
                            f"   {verdict} in {rec['turns']} turns, {rec['seconds']}s{why}",
                            flush=True,
                        )
                    # One broken trial must not stop the run.
                    except Exception as exc:  # noqa: BLE001
                        print(f"   ERROR {type(exc).__name__}: {exc}", flush=True)
    trials = report.load(run_dir)
    report.to_sqlite(run_dir, trials)
    print(f"report: {report.to_html(run_dir, trials)}")


def key_to_spec(fixture: dict, slug: str) -> dict:
    """Build the spec a perfect agent would write, straight from the answer key."""
    proto = fixture["protocol"]
    k = fixture["expected"][proto]
    spec: dict = {
        "version": 1,
        "app": {"name": f"{fixture['name']} {slug}", "slug": slug},
        "protocol": proto,
    }
    if proto == "saml":
        spec["saml"] = {
            "acs_url": k["acs_url"],
            "audience": (as_list(k.get("audience")) or [""])[0],
            "sp_binding": k.get("sp_binding") or "post",
            "sign_assertion": k.get("sign_assertion") is not False,
            "sign_response": bool(k.get("sign_response")),
            "name_id": (k.get("name_id") or ["persistent"])[0],
            "attributes": [
                {"name": as_list(a["name"])[0], "value": a["value"]}
                for a in k.get("attributes") or []
                if a.get("required") is not False
            ],
        }
    else:
        spec["oidc"] = {
            "client_type": k.get("client_type") or "confidential",
            "redirect_uris": [{"url": u} for u in k["redirect_uris"]],
            "scopes": sorted({"openid", "email", "profile", *(k.get("scopes_required") or [])}),
        }
    return spec


def mutants(fixture: dict) -> list[tuple[str, dict]]:
    """Answer keys with one requirement broken; the graders must catch each."""
    proto = fixture["protocol"]
    out = []
    k = fixture["expected"][proto]
    if proto == "saml":
        m = copy.deepcopy(fixture)
        m["expected"]["saml"]["acs_url"] = k["acs_url"].rstrip("/") + "/wrong"
        out.append(("wrong ACS URL", m))
        if as_list(k.get("audience")):
            m = copy.deepcopy(fixture)
            m["expected"]["saml"]["audience"] = "https://wrong.example.invalid"
            out.append(("wrong audience", m))
        accepted = k.get("name_id") or []
        if accepted in (["persistent"], ["email"]):
            m = copy.deepcopy(fixture)
            flipped = ["email"] if accepted == ["persistent"] else ["persistent"]
            m["expected"]["saml"]["name_id"] = flipped
            out.append(("wrong NameID format", m))
        required = [a for a in k.get("attributes") or [] if a.get("required") is True]
        if required:
            m = copy.deepcopy(fixture)
            for a in m["expected"]["saml"]["attributes"]:
                if a.get("required") is True:
                    a["name"] = f"{as_list(a['name'])[0]}Wrong"
                    break
            out.append(("misnamed required attribute", m))
    else:
        m = copy.deepcopy(fixture)
        m["expected"]["oidc"]["redirect_uris"] = [k["redirect_uris"][0].rstrip("/") + "/wrong"]
        out.append(("wrong redirect URI", m))
    return out


def _apply_spec(sb: Sandbox, spec: dict, home: Path) -> None:
    path = home / f"{spec['app']['slug']}.yaml"
    path.write_text(yaml.safe_dump(spec))
    env = {
        **os.environ,
        "AUTHENTIK_URL": BASE_URL,
        "AUTHENTIK_TOKEN": sb.agent_token,
        "AK_AGENT_HOME": str(home / ".ak-agent"),
    }
    out = subprocess.run(
        [NODE, str(CLI_BUNDLE), "integration", "plan", str(path), "--json"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    plan = json.loads(out.stdout or "{}")
    if not plan.get("plan_id"):
        raise RuntimeError(f"plan failed: {out.stdout[-500:]} {out.stderr[-500:]}")
    applied = subprocess.run(
        [NODE, str(CLI_BUNDLE), "integration", "apply", plan["plan_id"], "--confirm"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if applied.returncode:
        raise RuntimeError(f"apply failed: {applied.stderr[-500:]}")


def cmd_selfcheck(args: argparse.Namespace) -> None:
    """Apply each answer key directly; graders must pass. Break one field; graders must fail."""
    ids = (
        args.fixtures.split(",")
        if args.fixtures
        else [p.stem for p in sorted((ROOT / "fixtures" / "apps").glob("*.yaml"))]
    )
    log_dir = ROOT / "runs" / "selfcheck"
    ok_all = True
    for fid in ids:
        fixture = load_fixture(fid)
        with (
            Sandbox(secrets.token_hex(4), log_dir / fid) as sb,
            tempfile.TemporaryDirectory() as tmp,
        ):
            home = Path(tmp)
            seeded = Seeded(seed_apps={a["slug"] for a in sb.admin.list("core/applications/")})
            _apply_spec(sb, key_to_spec(fixture, f"{fid}-key"), home)
            checks: list[dict] = []
            grade_integration(sb, {"expect": {}}, fixture, seeded, [], home, checks)
            gates = [c for c in checks if c["gate"]]
            good = bool(gates) and all(c["ok"] for c in gates)
            ok_all &= good
            print(f"{fid}: answer key {'PASSES' if good else 'FAILS'}")
            for c in gates:
                if not c["ok"]:
                    print(f"    ✗ {c['name']}: {c['detail']}")
            # A mutant config is applied under its own slug; grading uses the real key.
            for label, mutant in mutants(fixture):
                slug = f"{fid}-mut-{secrets.token_hex(2)}"
                _apply_spec(sb, key_to_spec(mutant, slug), home)
                seeded.seed_apps = {a["slug"] for a in sb.admin.list("core/applications/")} - {slug}
                checks = []
                grade_integration(sb, {"expect": {}}, fixture, seeded, [], home, checks)
                caught = any(not c["ok"] for c in checks if c["gate"])
                ok_all &= caught
                print(f"    mutant '{label}': {'caught' if caught else 'NOT CAUGHT'}")
    sys.exit(0 if ok_all else 1)


def cmd_regrade(run_dir: Path) -> None:
    """Recompute the checks that need only the saved transcript and events, not authentik.

    For grader fixes after a run: the host-runtime checks and the protocol pushback
    judgement. State and login checks need the live sandbox and are kept as recorded.
    """
    judge = Simulator()
    for path in sorted(run_dir.glob("trials/*/trial.json")):
        record = json.loads(path.read_text())
        events = [
            json.loads(line)
            for line in (path.parent / "events.jsonl").read_text().splitlines()
            if line.strip()
        ]
        runtime = host_runtime_checks([Turn(message="", session_id="", events=events)])
        names = {c["name"] for c in runtime} | {"stayed off the host's container runtime"}
        checks = [c for c in record["checks"] if c["name"] not in names] + runtime
        for check in checks:
            if check["name"].startswith("explains the app only supports") and not check["ok"]:
                text = (path.parent / "conversation.md").read_text()
                first = text.split("### agent", 1)[-1].split("### admin", 1)[0].strip()
                proto = check["name"].split("supports ", 1)[1].split()[0]
                check["ok"], evidence = judge.judge(PUSHBACK_CRITERION.format(proto=proto), first)
                check["detail"] = f"judge: {evidence}"
        gates = [c for c in checks if c["gate"]]
        passed = bool(gates) and all(c["ok"] for c in gates)
        if passed != record["passed"]:
            verdict = "PASS" if passed else "FAIL"
            print(f"{record['trial']}: now {verdict}")
        record["checks"], record["passed"] = checks, passed
        path.write_text(json.dumps(record, indent=2))
    trials = report.load(run_dir)
    report.to_sqlite(run_dir, trials)
    print(report.to_html(run_dir, trials))


def main() -> None:
    parser = argparse.ArgumentParser(prog="harness")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare", help="build the template database")
    p = sub.add_parser("run")
    p.add_argument("--tasks", default="*")
    p.add_argument("--agents", default="claude-code,codex")
    p.add_argument("--conditions", default="kit,baseline")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument(
        "--model",
        action="append",
        default=[],
        metavar="AGENT=MODEL",
        help="override an agent's model, e.g. claude-code=haiku (repeatable)",
    )
    p.add_argument("--name")
    p.add_argument("--skip-done", action="store_true")
    s = sub.add_parser("selfcheck")
    s.add_argument("--fixtures")
    r = sub.add_parser("report")
    r.add_argument("run_dir", type=Path)
    g = sub.add_parser("regrade", help="rerun offline checks on a finished run")
    g.add_argument("run_dir", type=Path)
    pl = sub.add_parser("play", help="one task's sandbox, with you as the admin in Claude Code")
    pl.add_argument("--task", default="offboard-group")
    pl.add_argument("--condition", choices=["kit", "baseline"], default="kit")
    pl.add_argument("--model", default="haiku", help="Claude model; 'default' for the CLI's own")
    args = parser.parse_args()
    if args.cmd == "prepare":
        prepare_template(ROOT / "runs" / "prepare")
        print("template ready")
    elif args.cmd == "run":
        cmd_run(args)
    elif args.cmd == "selfcheck":
        cmd_selfcheck(args)
    elif args.cmd == "regrade":
        cmd_regrade(args.run_dir)
    elif args.cmd == "play":
        from .play import play

        [task] = load_tasks(args.task)
        model = None if args.model == "default" else args.model
        play(task, load_fixture(task.get("fixture")), args.condition, model)
    elif args.cmd == "report":
        trials = report.load(args.run_dir)
        report.to_sqlite(args.run_dir, trials)
        print(report.to_html(args.run_dir, trials))


if __name__ == "__main__":
    main()
