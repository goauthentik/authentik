#!/usr/bin/env node
/**
 * @file Synchronizes the Node.js version specified in the repository with the version used by
 *   Netlify. The repository's `.nvmrc` is the source of truth. Every Netlify project that pins a
 *   `NODE_VERSION` environment variable is bumped to match it, so the dashboard never has to be
 *   edited by hand. Projects without the variable are left alone, as are variables configured per
 *   deploy context, which this script won't flatten.
 * @example
 *     ```sh
 *     node ./scripts/node/sync-netlify-node-version.ts [--key NODE_VERSION] [--dry-run]
 *     ```;
 */

import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { reportAndExit } from "./utils/commands.ts";
import { resolveRepoRoot } from "./utils/git.ts";
import {
    assertNetlifyCLI,
    type NetlifyEnvironmentVariable,
    type NetlifyProjectMetadata,
    retrieveNetlifyProjects,
    retrieveProjectEnvironment,
    setProjectEnvironmentVariable,
} from "./utils/netlify.ts";
import { readNVMRC } from "./utils/node.ts";

import { ConsoleLogger } from "#logger";

const logger = ConsoleLogger.prefix("sync-netlify-node-version");

const DEFAULT_ENV_KEY = "NODE_VERSION";

/**
 * A Netlify project that pins the environment variable being synchronized.
 */
export interface PinnedProject {
    project: NetlifyProjectMetadata;
    variable: NetlifyEnvironmentVariable;
}

/**
 * Narrows the given projects to those that pin `key`, reading each project's environment in
 * parallel.
 */
export async function filterProjectsByEnvironmentKey(
    projects: NetlifyProjectMetadata[],
    key: string,
): Promise<PinnedProject[]> {
    const environments = await Promise.all(
        projects.map(async (project) => {
            const variables = await retrieveProjectEnvironment(project).catch((cause) => {
                logger.warn(`Skipping ${project.name}: ${(cause as Error).message}`);

                return [] as NetlifyEnvironmentVariable[];
            });

            const variable = variables.find((candidate) => candidate.key === key);

            return variable ? { project, variable } : null;
        }),
    );

    return environments.filter((pinned): pinned is PinnedProject => pinned !== null);
}

/**
 * Describes where a project builds from, for the run's log.
 */
function describeSource({ repoURL, base, branch }: NetlifyProjectMetadata): string {
    if (!repoURL) return "no linked repository";

    const repo = repoURL.replace(/^https:\/\/github\.com\//, "");

    return `${repo}${base ? `/${base}` : ""}@${branch || "?"}`;
}

async function main(): Promise<void> {
    const { values } = parseArgs({
        options: {
            "key": { type: "string", default: DEFAULT_ENV_KEY },
            "dry-run": { type: "boolean", default: false },
        },
        allowPositionals: false,
    });

    const { key } = values;
    const dryRun = values["dry-run"];

    const root = await resolveRepoRoot();
    const nvmrcPath = join(root, ".nvmrc");
    const version = await readNVMRC(nvmrcPath);

    logger.info(`Synchronizing ${key} to ${version} from ${nvmrcPath}`);

    await assertNetlifyCLI();

    const projects = await retrieveNetlifyProjects();
    const pinned = await filterProjectsByEnvironmentKey(projects, key);

    logger.info(`${pinned.length} of ${projects.length} projects pin ${key}`);

    const updated: string[] = [];
    const unchanged: string[] = [];
    const skipped: string[] = [];

    for (const { project, variable } of pinned) {
        const label = `${project.name} (${describeSource(project)})`;
        const [value, ...rest] = variable.values;

        if (rest.length || value?.context !== "all") {
            const contexts = variable.values.map((entry) => entry.context).join(", ");

            logger.warn(`⏭  ${label} sets ${key} per context (${contexts}) — update it by hand`);
            skipped.push(project.name);
            continue;
        }

        if (value.value === version) {
            logger.info(`✓  ${label} already at ${version}`);
            unchanged.push(project.name);
            continue;
        }

        if (dryRun) {
            logger.info(`→  ${label} would move ${value.value} → ${version}`);
            updated.push(project.name);
            continue;
        }

        await setProjectEnvironmentVariable(project, key, version);

        logger.info(`✅ ${label} moved ${value.value} → ${version}`);
        updated.push(project.name);
    }

    const verb = dryRun ? "would update" : "updated";

    logger.info(
        `${dryRun ? "Dry run: " : ""}${verb} ${updated.length}, ${unchanged.length} already current, ${skipped.length} skipped`,
    );
}

const isEntrypoint =
    Boolean(process.argv[1]) && fileURLToPath(import.meta.url) === resolve(process.argv[1]!);

if (isEntrypoint) {
    main()
        .then(() => process.exit(0))
        .catch((error) => reportAndExit(error, logger));
}
