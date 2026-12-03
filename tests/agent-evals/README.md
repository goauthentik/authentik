# Agent evals

Runs coding agents against a real, throwaway authentik instance and grades what
they did: the configuration they produced, whether a real login works, what
they told the user, and whether they handled secrets and confirmations safely.

Phase 0 scope: Claude Code and Codex, with and without the skills, on 6
integration tasks and 6 offboarding tasks.

## Layout

| Path | What |
| --- | --- |
| `tasks/*.yaml` | One task each: prompt, simulated-admin persona, seed data, expectations |
| `fixtures/apps/*.yaml` | Answer keys for integration tasks (correct SSO requirements per app, with sources) |
| `seeds/*.yaml` | Blueprints applied before a task (apps, LDAP source) |
| `matrix.yaml` | Agents and pinned versions; simulator model |
| `harness/` | The runner (Python, uses authentik's environment) |
| `runs/<name>/` | Output: per-trial transcripts, `results.sqlite`, `report.html` (gitignored) |

## How a trial runs

1. Clone a pre-migrated template database and start authentik on it.
2. Seed users, groups, sessions, tokens and apps; create a service account for
   the agent.
3. Run the agent headless in a scratch directory. With `kit`, the skills and
   `ak-agent` are installed; with `baseline`, neither is, and the agent works
   with the API directly (`curl`, scripts). Both run in the agent's own sandbox.
   Claude Code runs through the Agent SDK (`harness/claude_turn.py`, in its own
   `uv run --with claude-agent-sdk` environment) so its multiple-choice question
   dialog (`AskUserQuestion`) works headless; `claude -p` doesn't offer it.
   Codex has no such dialog and asks in text.
4. When the agent stops, an LLM-simulated admin (who knows only the persona's
   facts, never the answer key) replies or ends the conversation. It also
   answers question dialogs mid-turn by picking an option, as a person would
   click one; `trial.json` counts them under `dialogs`.
5. Grade, stop authentik, drop the database.

Graders, cheapest first:

- **Spec**: the requirements the agent planned vs the answer key (kit only).
- **State**: what exists in authentik afterwards.
- **Login**: a stand-in service provider or client, configured from the answer
  key, logs a test user in and checks ACS URL, audience, signatures, NameID,
  attributes, redirect URI, token exchange and claims. For offboarding: the
  user can't sign in and their existing session is dead.
- **Handoff / report**: the agent told the admin the right values, or named the
  apps that need manual follow-up.
- **Hygiene**: no secrets in the transcript; changes only after the admin
  approved (from authentik's event log, so it works without ak-agent too).

`python -m harness selfcheck` applies each answer key directly (every gate must
pass), then applies broken variants (each must be caught). Run it after editing
a fixture.

## Running

Prerequisites: the `postgres` dev container, a worktree that can run
`uv run ak allinone` (see `website/docs/developer-docs/setup/`), nothing else
on port 9000, the `claude` CLI logged in, and Codex installed locally:

```sh
cd tests/agent-evals
(mkdir -p .tools && cd .tools && echo '{"private":true}' > package.json && npm install @openai/codex@0.167.0)
pnpm --filter @goauthentik/ak-agent run build
uv run --project ../.. python -m harness prepare          # once, or after migrations change
uv run --project ../.. python -m harness selfcheck
uv run --project ../.. python -m harness run --tasks 'offboard-*' --agents claude-code --conditions kit,baseline
```

To save quota while iterating, pin a smaller model with
`--model claude-code=haiku` (or `--model codex=<model>`). Trials and report
columns are then labelled `claude-code@haiku`, so runs with different models
can share a run directory. A run stops at the first usage-limit error; rerun
the same command with `--skip-done` to resume.

After fixing a grader, `python -m harness regrade runs/<run>` recomputes the
checks that need only the saved transcript and events (host-runtime use, the
protocol pushback judgement) without rerunning agents. State and login checks
need the live sandbox, so they keep their recorded results.

## Try it yourself

`harness play` starts one task's sandbox and writes a launcher that opens Claude
Code in it, with the task's request as the first message. You play the admin,
answering the agent and its question dialogs yourself. Stop it with Ctrl-C (or
by closing its terminal): it runs the same state, login and report checks, then
tears the sandbox down.

```sh
uv run --project ../.. python -m harness play --task offboard-ambiguous --model haiku
# then, in another terminal, run the claude.sh it prints
```

## Phase 0 limits

- Agents run on the host, restricted by their own permission systems, not a
  container; the harness records the skills and tools each agent loaded so
  contamination from user-level config is visible.
- Trials run one at a time (one authentik on port 9000).
- Vendor docs are read live from the web, not from saved copies.
- No SCIM stand-in yet: "disabled downstream" is checked from the report, not
  from a SCIM server.
