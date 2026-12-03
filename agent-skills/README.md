# authentik agent skills

Skills and a small CLI that let coding agents (Claude Code, Codex, and others
that read `SKILL.md`) administer authentik.

| Skill                                                                | Does                                                                                                           |
| -------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| [`authentik-integrate-app`](skills/authentik-integrate-app/SKILL.md) | Sets up SAML or OIDC SSO (optionally SCIM) for any application, with or without an authentik integration guide |
| [`authentik-offboard-user`](skills/authentik-offboard-user/SKILL.md) | Deactivates or schedules offboarding for a user and reports every place they may still have access             |

Nothing here is specific to one application. The integration skill researches
the app, writes a requirements spec, and lets authentik validate a plan before
applying it.

## The ak-agent CLI

`cli/` is a TypeScript CLI built on the generated `@goauthentik/api` client. It
is bundled into one file and copied into each skill's `scripts/` directory.

```sh
pnpm --filter @goauthentik/ak-agent run build   # → cli/dist/ak-agent.mjs
export AUTHENTIK_URL=https://authentik.company AUTHENTIK_TOKEN=...
node cli/dist/ak-agent.mjs --help
```

Design rules:

- Every write needs `--confirm`, so the agent has to show a plan or an impact
  preview first.
- Integrations are applied as one blueprint through
  `/managed/blueprints/import/`, so they are atomic; `/managed/blueprints/validate/`
  is the dry run. `integration remove` undoes an apply.
- Secrets (client secrets, SCIM tokens, certificates) go to files, never to
  stdout.
- Every command appends a JSONL record of what it did and every HTTP request it
  made (`$AK_AGENT_LOG`), so you can audit what an agent did. The evals
  grade from it.

## Using the skills

Copy `skills/*` into your agent's skills directory (`.claude/skills/` for Claude
Code, `.agents/skills/` for Codex) after building the CLI, and set
`AUTHENTIK_URL` and `AUTHENTIK_TOKEN` in the agent's environment.

## Evals

See [`tests/agent-evals`](../tests/agent-evals/README.md).
