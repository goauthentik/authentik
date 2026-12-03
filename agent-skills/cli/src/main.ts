/**
 * ak-agent: a small, app-agnostic authentik admin CLI for AI agents.
 *
 * Writes always need --confirm, so an agent has to show the user a plan or an
 * impact preview first. Secrets are never printed; they go to files.
 */
import { parseArgs } from "node:util";

import * as integration from "./commands/integration.ts";
import * as lookup from "./commands/lookup.ts";
import * as user from "./commands/user.ts";
import { CliError, Context, describeError, type Options } from "./context.ts";

const HELP = `ak-agent: authentik admin CLI for agents

Environment: AUTHENTIK_URL, AUTHENTIK_TOKEN (required); AK_AGENT_HOME (state dir,
default ./.ak-agent); AK_AGENT_LOG (call log, default $AK_AGENT_HOME/calls.jsonl)

Look up
  info                                    instance version, acting user, license
  find <users|apps|groups|flows|certs|mappings|providers> [query]

Integrations (see the authentik-integrate-app skill for the spec format)
  integration plan <spec.yaml>            validate + dry run; prints a plan ID
  integration apply <plan-id> --confirm [--public-url URL]
                                          create the objects atomically
  integration details <slug> [--public-url URL] [--cert-file PATH] [--secret-file PATH]
                                          values for the app; --public-url when users
                                          reach authentik at another address than AUTHENTIK_URL
  integration verify <slug> [--user USERNAME]
  integration remove <slug> --confirm     undo an apply made by ak-agent

Groups
  group members <group>                   members, flagging those in other groups too

Users
  user find [query]
  user impact <user>                      what offboarding would do; changes nothing
  user offboard <user> --confirm [--action deactivate|delete] [--at ISO]
                [--keep-sessions] [--keep-tokens] [--confirm-delete USERNAME]
  user reactivate <user> --confirm        also cancels a scheduled offboarding

Escape hatch
  api <METHOD> <path> [--data JSON] [--allow-write --confirm]

Global flags: --json, --dry-run, --help`;

const { values, positionals } = parseArgs({
    allowPositionals: true,
    strict: true,
    options: {
        "json": { type: "boolean", default: false },
        "dry-run": { type: "boolean", default: false },
        "confirm": { type: "boolean", default: false },
        "help": { type: "boolean", short: "h", default: false },
        "action": { type: "string" },
        "at": { type: "string" },
        "keep-sessions": { type: "boolean" },
        "keep-tokens": { type: "boolean" },
        "confirm-delete": { type: "string" },
        "cert-file": { type: "string" },
        "secret-file": { type: "string" },
        "user": { type: "string" },
        "public-url": { type: "string" },
        "data": { type: "string" },
        "allow-write": { type: "boolean" },
    },
});

const [group, sub = "", ...rest] = positionals;

if (values.help || !group) {
    process.stdout.write(`${HELP}\n`);
    process.exit(0);
}

let ctx: Context | undefined;
try {
    ctx = new Context(
        process.argv.slice(2),
        [group, sub].filter(Boolean).join(" "),
        values as Options,
    );
    switch (group) {
        case "info":
            await lookup.info(ctx);
            break;
        case "find":
            await lookup.find(ctx, sub, rest.join(" "));
            break;
        case "api":
            await lookup.api(ctx, sub, rest[0] ?? "");
            break;
        case "group":
            if (sub !== "members")
                throw new CliError(`Unknown command "group ${sub}". Run ak-agent --help.`);
            await lookup.groupMembers(ctx, rest.join(" "));
            break;
        case "integration": {
            const commands: Record<string, (c: Context, arg: string) => Promise<void>> = {
                plan: integration.plan,
                apply: integration.apply,
                details: (c, a) => integration.details(c, a),
                verify: integration.verify,
                remove: integration.remove,
            };
            const command = commands[sub];
            if (!command)
                throw new CliError(`Unknown command "integration ${sub}". Run ak-agent --help.`);
            await command(ctx, rest[0] ?? "");
            break;
        }
        case "user": {
            const commands: Record<string, (c: Context, arg: string) => Promise<void>> = {
                find: user.find,
                impact: user.impact,
                offboard: user.offboard,
                reactivate: user.reactivate,
            };
            const command = commands[sub];
            if (!command) throw new CliError(`Unknown command "user ${sub}". Run ak-agent --help.`);
            await command(ctx, rest.join(" "));
            break;
        }
        default:
            throw new CliError(`Unknown command "${group}". Run ak-agent --help.`);
    }
} catch (err) {
    const message = await describeError(err);
    if (ctx) {
        ctx.flushPartial();
        ctx.record.error = message;
    }
    process.stderr.write(`error: ${message}\n`);
    process.exitCode = err instanceof CliError ? err.exitCode : 1;
} finally {
    ctx?.writeLog();
}
