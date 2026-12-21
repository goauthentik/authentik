#!/usr/bin/env node
/**
 * @file Synchronizes Netlify's configuration to use the latest release branch. After a release is
 *   tagged, the projects that publish the release documentation still build from the previous
 *   release branch, so `docs.goauthentik.io/releases/<year>.<minor>` 404s until each one is
 *   repointed by hand. This repoints every project already tracking a `version-*` branch of this
 *   repository, then queues a cache-clearing rebuild.
 * @example
 *     ```sh
 *     node ./scripts/node/sync-netlify-release-branch.ts --version 2026.11 [--dry-run] [--no-build]
 *     ```;
 */

import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { reportAndExit } from "./utils/commands.ts";
import { resolveRemoteBranch, resolveRemoteURL } from "./utils/git.ts";
import {
    assertNetlifyCLI,
    type NetlifyProjectMetadata,
    retrieveNetlifyProjects,
    setProjectBranch,
    triggerProjectBuild,
} from "./utils/netlify.ts";

import { ConsoleLogger } from "#logger";

const logger = ConsoleLogger.prefix("sync-netlify-release-branch");

/**
 * Matches a release series, i.e. `2026.11`, without the patch component.
 */
const RELEASE_SERIES_PATTERN = /^\d{4}\.\d{1,2}$/;

/**
 * Matches the branch names a release series is published from.
 */
const RELEASE_BRANCH_PATTERN = /^version-/;

/**
 * Reduces a git remote URL to its `owner/name` slug, so an SSH remote and an HTTPS one compare
 * equal.
 */
export function parseRepositorySlug(remoteURL: string): string | null {
    const match = /(?:github\.com[:/])([^/]+\/[^/]+?)(?:\.git)?$/.exec(remoteURL.trim());

    return match?.[1]?.toLowerCase() || null;
}

/**
 * Narrows the given projects to those publishing a release branch of `repositorySlug`.
 *
 * A project that has been pointed somewhere else, such as `main`, isn't a release publisher and
 * isn't claimed here.
 */
export function filterProjectsByReleaseBranch(
    projects: NetlifyProjectMetadata[],
    repositorySlug: string,
): NetlifyProjectMetadata[] {
    return projects.filter((project) => {
        if (!project.branch || !RELEASE_BRANCH_PATTERN.test(project.branch)) return false;

        return parseRepositorySlug(project.repoURL || "") === repositorySlug;
    });
}

async function main(): Promise<void> {
    const { values } = parseArgs({
        options: {
            "version": { type: "string" },
            "dry-run": { type: "boolean", default: false },
            "build": { type: "boolean", default: true },
        },
        allowPositionals: false,
    });

    const { version } = values;
    const dryRun = values["dry-run"];

    if (!version || !RELEASE_SERIES_PATTERN.test(version)) {
        throw new Error(
            `--version must name a release series such as 2026.11, not ${version || "(nothing)"}`,
        );
    }

    const branch = `version-${version}`;
    const remoteURL = await resolveRemoteURL();
    const repositorySlug = parseRepositorySlug(remoteURL);

    if (!repositorySlug) {
        throw new Error(`Could not read a repository slug from the origin remote: ${remoteURL}`);
    }

    // Pointing production at a branch that doesn't exist takes the site down until someone
    // notices, so confirm it before touching any project.
    const head = await resolveRemoteBranch(branch);

    if (!head) {
        throw new Error(`${repositorySlug} has no branch named ${branch}`);
    }

    logger.info(`Synchronizing release branch to ${branch} (${head.slice(0, 10)})`);

    await assertNetlifyCLI();

    const projects = await retrieveNetlifyProjects();
    const publishers = filterProjectsByReleaseBranch(projects, repositorySlug);

    if (!publishers.length) {
        throw new Error(
            `No Netlify project tracks a version-* branch of ${repositorySlug}. ` +
                `Repoint one by hand, or check that the CLI is authenticated to the right account.`,
        );
    }

    logger.info(`${publishers.length} of ${projects.length} projects publish a release branch`);

    for (const project of publishers) {
        if (project.branch === branch) {
            logger.info(`✓  ${project.name} already builds ${branch}`);
            continue;
        }

        if (dryRun) {
            logger.info(`→  ${project.name} would move ${project.branch} → ${branch}`);
            continue;
        }

        await setProjectBranch(project, branch);
        logger.info(`✅ ${project.name} moved ${project.branch} → ${branch}`);

        if (!values.build) continue;

        await triggerProjectBuild(project);
        logger.info(`🔨 ${project.name} queued a cache-clearing rebuild`);
    }

    if (dryRun) {
        logger.info(`Dry run: nothing was changed`);
    }
}

const isEntrypoint =
    Boolean(process.argv[1]) && fileURLToPath(import.meta.url) === resolve(process.argv[1]!);

if (isEntrypoint) {
    main()
        .then(() => process.exit(0))
        .catch((error) => reportAndExit(error, logger));
}
