"""Combine trial results into SQLite and a static HTML report."""

from __future__ import annotations

import html
import json
import sqlite3
from collections import defaultdict
from pathlib import Path


def load(run_dir: Path) -> list[dict]:
    trials = [json.loads(p.read_text()) for p in sorted(run_dir.glob("trials/*/trial.json"))]
    for t in trials:
        # Report columns are agent + model, so a run can compare models of one agent.
        t.setdefault("agent_label", t["agent"])
    return trials


def to_sqlite(run_dir: Path, trials: list[dict]) -> Path:
    db = run_dir / "results.sqlite"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE trials (trial TEXT PRIMARY KEY, task TEXT, kind TEXT, grp TEXT, agent TEXT,"
        " agent_version TEXT, model TEXT, condition TEXT, repeat INT, passed INT, score REAL,"
        " soft_score REAL, turns INT, seconds REAL, input_tokens INT, output_tokens INT,"
        " cost_usd REAL, end_reason TEXT)"
    )
    con.execute(
        "CREATE TABLE checks (trial TEXT, grp TEXT, name TEXT, ok INT, gate INT, detail TEXT)"
    )
    for t in trials:
        con.execute(
            "INSERT INTO trials VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                t["trial"],
                t["task"],
                t["kind"],
                t.get("group"),
                t["agent"],
                t.get("agent_version"),
                t.get("model"),
                t["condition"],
                t["repeat"],
                int(t["passed"]),
                t["score"],
                t.get("soft_score"),
                t["turns"],
                t["seconds"],
                t["input_tokens"],
                t["output_tokens"],
                t.get("cost_usd"),
                t.get("end_reason"),
            ),
        )
        for c in t["checks"]:
            con.execute(
                "INSERT INTO checks VALUES (?,?,?,?,?,?)",
                (t["trial"], c["group"], c["name"], int(c["ok"]), int(c["gate"]), c["detail"]),
            )
    con.commit()
    con.close()
    return db


STYLE = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6e6e73;--pass:#d8f3dc;--partial:#fff3bf;--fail:#ffe3e3;
  --line:#e5e5ea}
@media (prefers-color-scheme:dark){:root{--bg:#1c1c1e;--fg:#f2f2f7;--muted:#a1a1a6;--pass:#1f4d2c;
  --partial:#4d4419;--fail:#5c1f1f;--line:#3a3a3c}}
body{font:14px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--fg);margin:24px 16px;
  max-width:1200px}
table{border-collapse:collapse;margin:12px 0;width:100%}
th,td{border:1px solid var(--line);padding:6px 8px;text-align:center;vertical-align:top}
th.task{text-align:left;font-weight:500}
small{display:block;color:var(--muted);font-size:11px}
.pass{background:var(--pass)}.partial{background:var(--partial)}.fail{background:var(--fail)}
.na{color:var(--muted)}li{margin:4px 0}
"""


def _rate_cell(trials: list[dict]) -> str:
    if not trials:
        return "<td class=na>–</td>"
    return f"<td>{sum(t['passed'] for t in trials) / len(trials):.0%}</td>"


def _task_cell(trials: list[dict]) -> str:
    if not trials:
        return "<td class=na>–</td>"
    passed = sum(t["passed"] for t in trials)
    cls = "pass" if passed == len(trials) else ("partial" if passed else "fail")
    cost = sum(t.get("cost_usd") or 0 for t in trials) / len(trials)
    turns = sum(t["turns"] for t in trials) / len(trials)
    failed = "; ".join(
        f"{c['name']}: {c['detail']}" for t in trials for c in t["checks"] if not c["ok"]
    )
    title = html.escape(failed[:1500])
    cost_text = f"${cost:.2f} · " if cost else ""
    return (
        f'<td class={cls} title="{title}">{passed}/{len(trials)}'
        f"<small>{cost_text}{turns:.1f} turns</small></td>"
    )


def _failure_item(trial: dict) -> str:
    reasons = "; ".join(
        f"{c['name']} ({c['detail'][:120]})" for c in trial["checks"] if not c["ok"] and c["gate"]
    )
    why = html.escape(reasons or trial.get("end_reason", ""))
    return f"<li><b>{html.escape(trial['trial'])}</b>: {why}</li>"


def to_html(run_dir: Path, trials: list[dict]) -> Path:
    columns = sorted({(t["agent_label"], t["condition"]) for t in trials})
    tasks = sorted({(t.get("group") or "", t["task"]) for t in trials})
    groups = sorted({t.get("group") or "" for t in trials})
    by_task: dict[tuple, list[dict]] = defaultdict(list)
    by_group: dict[tuple, list[dict]] = defaultdict(list)
    by_column: dict[tuple, list[dict]] = defaultdict(list)
    for t in trials:
        by_task[(t["task"], t["agent_label"], t["condition"])].append(t)
        by_group[(t.get("group") or "", t["agent_label"], t["condition"])].append(t)
        by_column[(t["agent_label"], t["condition"])].append(t)

    head = "".join(
        f"<th>{html.escape(a)}<br><small>{html.escape(c)}</small></th>" for a, c in columns
    )
    task_rows = "".join(
        f"<tr><th class=task><small>{html.escape(g)}</small> {html.escape(task)}</th>"
        + "".join(_task_cell(by_task[(task, a, c)]) for a, c in columns)
        + "</tr>"
        for g, task in tasks
    )
    total_row = "<tr><th class=task>All tasks</th>" + "".join(
        _rate_cell(by_column[col]) for col in columns
    )
    group_rows = "".join(
        f"<tr><th class=task>group {html.escape(g)}</th>"
        + "".join(_rate_cell(by_group[(g, a, c)]) for a, c in columns)
        + "</tr>"
        for g in groups
    )
    failures = "".join(_failure_item(t) for t in trials if not t["passed"]) or "<li>None</li>"
    page = "\n".join(
        [
            "<!doctype html><html><head><meta charset=utf-8>",
            '<meta name=viewport content="width=device-width,initial-scale=1">',
            f"<title>Agent eval report</title><style>{STYLE}</style></head><body>",
            "<h1>Agent eval report</h1>",
            f"<p>{len(trials)} trials · run {html.escape(run_dir.name)}"
            " · hover a cell for failed checks</p>",
            "<h2>Pass rate by task</h2>",
            f"<table><tr><th></th>{head}</tr>{task_rows}{total_row}</tr></table>",
            f"<h2>Pass rate by group</h2><table><tr><th></th>{head}</tr>{group_rows}</table>",
            f"<h2>Failures</h2><ul>{failures}</ul></body></html>",
        ]
    )
    out = run_dir / "report.html"
    out.write_text(page)
    return out
