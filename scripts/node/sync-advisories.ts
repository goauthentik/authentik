#!/usr/bin/env node
/**
 * @file Syncs published GitHub Security Advisories into `website/docs/security/advisories/`.
 *   GitHub is the source of truth for security advisories. Each published advisory is written to
 *   `website/docs/security/advisories/<GHSA-ID>.mdx` with `published` frontmatter, its CVE/GHSA
 *   heading, GitHub credits, summary, and MDX-safe description. Existing files not returned by the
 *   API are left untouched so published URLs never disappear silently.
 * @example
 *     ```sh
 *     node ./scripts/node/sync-advisories.ts [--repo goauthentik/authentik]
 *     ```;
 */

import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs, promisify } from "node:util";

import { fetchPublishedAdvisories, type PublishedAdvisory } from "./advisories/github.ts";
import { renderAdvisory } from "./advisories/render.ts";
import { reportAndExit } from "./utils/commands.ts";
import { resolveRepoRoot } from "./utils/git.ts";

import { ConsoleLogger } from "#logger";

const logger = ConsoleLogger.prefix("sync-advisories");
const execFileAsync = promisify(execFile);

const DEFAULT_REPO = "goauthentik/authentik";
const ADVISORIES_DIR = "website/docs/security/advisories";

export interface SyncResult {
    added: string[];
    updated: string[];
    unchanged: string[];
}

/**
 * Renders, formats with `oxfmt`, and writes any added or changed advisory pages into `targetDir`.
 */
export async function syncAdvisories(
    advisories: PublishedAdvisory[],
    targetDir: string,
    root: string,
): Promise<SyncResult> {
    const stagingDir = await mkdtemp(join(tmpdir(), "authentik-advisories-"));
    const stagedFiles: Array<{ ghsaId: string; stagedPath: string; targetPath: string }> = [];

    try {
        for (const advisory of advisories) {
            const content = renderAdvisory(advisory);
            const filename = `${advisory.ghsa_id}.mdx`;
            const stagedPath = join(stagingDir, filename);

            await writeFile(stagedPath, content, "utf-8");
            stagedFiles.push({
                ghsaId: advisory.ghsa_id,
                stagedPath,
                targetPath: join(targetDir, filename),
            });
        }

        await execFileAsync("pnpm", ["exec", "oxfmt", "--write", stagingDir], {
            cwd: root,
            maxBuffer: 64 * 1024 * 1024,
        });

        await mkdir(targetDir, { recursive: true });
        const result: SyncResult = { added: [], updated: [], unchanged: [] };

        for (const { ghsaId, stagedPath, targetPath } of stagedFiles) {
            const formatted = await readFile(stagedPath, "utf-8");

            if (!existsSync(targetPath)) {
                await writeFile(targetPath, formatted, "utf-8");
                result.added.push(ghsaId);
                continue;
            }

            const existing = await readFile(targetPath, "utf-8");

            if (existing === formatted) {
                result.unchanged.push(ghsaId);
                continue;
            }

            await writeFile(targetPath, formatted, "utf-8");
            result.updated.push(ghsaId);
        }

        return result;
    } finally {
        await rm(stagingDir, { recursive: true, force: true });
    }
}

async function main(): Promise<void> {
    const { values } = parseArgs({
        options: {
            repo: {
                type: "string",
                default: process.env.GITHUB_REPOSITORY || DEFAULT_REPO,
            },
        },
        allowPositionals: false,
    });

    const repo = values.repo;
    const publicToken = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
    const privilegedToken = process.env.ADVISORIES_CREDITS_TOKEN;
    const root = await resolveRepoRoot();
    const targetDir = join(root, ADVISORIES_DIR);

    logger.info(`Fetching published security advisories from ${repo}`);
    const advisories = await fetchPublishedAdvisories(repo, { publicToken, privilegedToken });
    const { added, updated, unchanged } = await syncAdvisories(advisories, targetDir, root);

    logger.info(
        `✅ Synced ${advisories.length} advisories (${added.length} added, ${updated.length} updated, ${unchanged.length} unchanged)`,
    );
}

const isEntrypoint =
    Boolean(process.argv[1]) && fileURLToPath(import.meta.url) === resolve(process.argv[1]!);

if (isEntrypoint) {
    main()
        .then(() => process.exit(0))
        .catch((error) => reportAndExit(error, logger));
}
