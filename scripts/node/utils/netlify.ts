/**
 * @file Utilities for interacting with Netlify projects.
 */

import { tmpdir } from "node:os";

import { $, type CommandTag } from "./commands.ts";

import { ConsoleLogger } from "#logger";

const logger = ConsoleLogger.prefix("netlify");

//#region CLI

/**
 * Command prefixes tried when locating the Netlify CLI, in order of preference.
 */
const CLI_CANDIDATES = ["netlify", "npx --yes netlify-cli"] as const;

/**
 * The CLI treats its working directory as a project, and inside a monorepo it prompts for which
 * workspace package to act on — a prompt `--force` doesn't cover. Running from outside the
 * repository keeps every invocation non-interactive, and `--site` identifies the project instead.
 */
const CLI_OPTIONS = { cwd: tmpdir() } as const;

let cli: CommandTag | null = null;

/**
 * Locates an authenticated Netlify CLI, memoizing the command prefix that worked.
 *
 * @throws {Error} If the CLI can't be found, or isn't logged in.
 */
export async function assertNetlifyCLI(): Promise<void> {
    if (cli) return;

    for (const prefix of CLI_CANDIDATES) {
        const tag = $.bind(prefix);
        const version = await tag`--version`(CLI_OPTIONS).catch(() => null);

        if (!version) continue;

        logger.debug(`Using \`${prefix}\` (${version})`);
        cli = tag;
        break;
    }

    if (!cli) {
        throw new Error(
            `Netlify CLI not found. Install it with \`pnpm add --global netlify-cli\`, or make \`npx\` available.`,
        );
    }

    await netlifyAPI("listAccountsForUser", {}).catch((cause) => {
        throw new Error(`Netlify CLI is not authenticated. Run \`netlify login\`.`, { cause });
    });
}

function assertReady(): CommandTag {
    if (!cli) {
        throw new Error(`Netlify CLI hasn't been located yet. Call \`assertNetlifyCLI\` first.`);
    }

    return cli;
}

/**
 * Serializes a payload for the CLI's `--data` flag, which is read as a single-quoted shell word.
 *
 * @throws {Error} If a value would break out of that quoting.
 */
function serializePayload(payload: Record<string, unknown>): string {
    const serialized = JSON.stringify(payload);

    if (serialized.includes("'")) {
        throw new Error(`Netlify API payload contains an unsupported quote: ${serialized}`);
    }

    return serialized;
}

/**
 * Calls a Netlify API method through the CLI, parsing its JSON response.
 *
 * @param method An operation ID, as listed by `netlify api --list`.
 * @throws {Error} If the call fails, or its response isn't JSON.
 */
async function netlifyAPI<T>(method: string, payload: Record<string, unknown>): Promise<T> {
    const output = await assertReady()`api ${method} --data '${serializePayload(payload)}'`(
        CLI_OPTIONS,
    );

    try {
        return JSON.parse(output) as T;
    } catch (cause) {
        throw new Error(`Netlify API method \`${method}\` returned a malformed response`, {
            cause,
        });
    }
}

//#endregion

//#region Projects

interface NetlifyAccountResponse {
    slug: string;
}

interface NetlifySiteResponse {
    id: string;
    name: string;
    admin_url: string;
    build_settings?: {
        repo_url?: string | null;
        base?: string | null;
        repo_branch?: string | null;
    } | null;
}

/**
 * A Netlify project, i.e. what the API and dashboard still call a site.
 */
export interface NetlifyProjectMetadata {
    id: string;
    name: string;
    accountSlug: string;
    adminURL: string;
    /**
     * The repository Netlify builds from, or `null` for projects deployed by CI.
     */
    repoURL: string | null;
    /**
     * The subdirectory within that repository which Netlify treats as the build root.
     */
    base: string | null;
    /**
     * The branch Netlify publishes production deploys from.
     */
    branch: string | null;
}

function normalize(value: string | null | undefined): string | null {
    const trimmed = value?.trim();

    return trimmed ? trimmed : null;
}

/**
 * Fetches every Netlify project visible to the authenticated user, across all of their accounts.
 */
export async function retrieveNetlifyProjects(): Promise<NetlifyProjectMetadata[]> {
    const accounts = await netlifyAPI<NetlifyAccountResponse[]>("listAccountsForUser", {});

    logger.debug(`Found ${accounts.length} accounts`);

    const projectsByAccount = await Promise.all(
        accounts.map(async ({ slug }) => {
            const sites = await netlifyAPI<NetlifySiteResponse[]>("listSitesForAccount", {
                account_slug: slug,
            });

            return sites.map((site) => {
                const buildSettings = site.build_settings || {};

                return {
                    id: site.id,
                    name: site.name,
                    accountSlug: slug,
                    adminURL: site.admin_url,
                    repoURL: normalize(buildSettings.repo_url),
                    base: normalize(buildSettings.base),
                    branch: normalize(buildSettings.repo_branch),
                } satisfies NetlifyProjectMetadata;
            });
        }),
    );

    return projectsByAccount.flat();
}

/**
 * Points a project's production deploys at a different branch.
 *
 * `updateSite` merges the given build settings into the project's existing ones, so the base
 * directory, package path and publish directory are left as they are.
 */
export async function setProjectBranch(
    project: NetlifyProjectMetadata,
    branch: string,
): Promise<void> {
    await netlifyAPI("updateSite", {
        site_id: project.id,
        body: { build_settings: { repo_branch: branch } },
    });
}

/**
 * Queues a production build for a project.
 *
 * @param clearCache Discards the build cache first, as the dashboard's "Clear cache and deploy
 *   site" does. A branch switch leaves a Docusaurus cache that describes the previous branch.
 */
export async function triggerProjectBuild(
    project: NetlifyProjectMetadata,
    clearCache = true,
): Promise<void> {
    // `clear_cache` is a query parameter on this endpoint, not part of a body.
    await netlifyAPI("createSiteBuild", { site_id: project.id, clear_cache: clearCache });
}

//#endregion

//#region Environment

/**
 * A single deploy context's value for an environment variable.
 */
export interface NetlifyEnvironmentValue {
    id: string;
    value: string;
    /**
     * The deploy context this value applies to, or `all`.
     */
    context: string;
    /**
     * The branch name, when the context is `branch`.
     */
    context_parameter?: string | null;
}

export interface NetlifyEnvironmentVariable {
    key: string;
    scopes: string[];
    values: NetlifyEnvironmentValue[];
    is_secret: boolean;
}

/**
 * Reads a project's environment variables, including each deploy context's value.
 */
export function retrieveProjectEnvironment(
    project: NetlifyProjectMetadata,
): Promise<NetlifyEnvironmentVariable[]> {
    return netlifyAPI<NetlifyEnvironmentVariable[]>("getEnvVars", {
        account_id: project.accountSlug,
        site_id: project.id,
    });
}

/**
 * Sets an environment variable across every deploy context and scope of a project.
 *
 * @throws {Error} If the value contains a character that can't be passed through the shell.
 */
export async function setProjectEnvironmentVariable(
    project: NetlifyProjectMetadata,
    key: string,
    value: string,
): Promise<void> {
    if (!/^[\w.@/+-]+$/.test(value)) {
        throw new Error(`Refusing to set ${key} to an unexpected value: ${value}`);
    }

    await assertReady()`env:set ${key} ${value} --site ${project.name} --force`(CLI_OPTIONS);
}

//#endregion
