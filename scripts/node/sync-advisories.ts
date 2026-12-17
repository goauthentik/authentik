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

import { reportAndExit } from "./utils/commands.ts";
import { resolveRepoRoot } from "./utils/git.ts";

import { ConsoleLogger } from "#logger";

import type { Heading, Nodes, PhrasingContent, Root } from "mdast";
import { fromMarkdown } from "mdast-util-from-markdown";
import { mdxToMarkdown } from "mdast-util-mdx";
import { type Options as ToMarkdownOptions, toMarkdown } from "mdast-util-to-markdown";

const logger = ConsoleLogger.prefix("sync-advisories");
const execFileAsync = promisify(execFile);

const DEFAULT_REPO = "goauthentik/authentik";
const GITHUB_API_ORIGIN = "https://api.github.com";
const GITHUB_API_VERSION = "2022-11-28";
const ADVISORIES_DIR = "website/docs/security/advisories";

const REPO_PATTERN = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const GHSA_ID_PATTERN = /^GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}$/;
const CVE_ID_PATTERN = /^CVE-\d{4}-\d{4,}$/;
const DATE_PREFIX_PATTERN = /^(\d{4}-\d{2}-\d{2})/;
const GITHUB_LOGIN_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/;
const NEXT_LINK_PATTERN = /<([^>]+)>;\s*rel="next"/;

const MARKDOWN_OPTIONS: ToMarkdownOptions = {
    bullet: "-",
    emphasis: "_",
    rule: "-",
    extensions: [mdxToMarkdown()],
};

const VISIBLE_CREDIT_STATES = new Set(["accepted", "pending"]);

export interface GitHubAdvisoryCredit {
    login?: string | null;
    type?: string | null;
}

export interface GitHubAdvisoryDetailedCredit {
    user?: {
        login?: string | null;
    } | null;
    type?: string | null;
    state?: string | null;
}

export interface GitHubAdvisory {
    ghsa_id: string;
    cve_id: string | null;
    summary: string;
    description: string | null;
    state: string;
    published_at: string | null;
    withdrawn_at: string | null;
    credits?: GitHubAdvisoryCredit[] | null;
    credits_detailed?: GitHubAdvisoryDetailedCredit[] | null;
}

export interface SyncResult {
    added: string[];
    updated: string[];
    unchanged: string[];
}

/**
 * Extracts the `rel="next"` pagination URL from a GitHub API `Link` header,
 * rejecting any URL outside `https://api.github.com` so auth headers never leak.
 */
export function parseNextLink(linkHeader: string | null): string | null {
    if (!linkHeader) return null;

    const match = NEXT_LINK_PATTERN.exec(linkHeader);
    const nextUrl = match?.[1];

    if (!nextUrl) return null;

    const parsed = new URL(nextUrl);

    if (parsed.origin !== GITHUB_API_ORIGIN) {
        throw new Error(
            `Refusing to follow pagination link to unexpected origin: ${parsed.origin}`,
        );
    }

    return parsed.toString();
}

/**
 * Fetches all published, non-withdrawn security advisories for a GitHub repository.
 */
export async function fetchPublishedAdvisories(
    repo: string,
    token?: string,
    fetchImpl: typeof fetch = fetch,
): Promise<GitHubAdvisory[]> {
    if (!REPO_PATTERN.test(repo)) {
        throw new Error(`Invalid repository "${repo}": expected "<owner>/<name>"`);
    }

    const headers: Record<string, string> = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": "authentik-sync-advisories",
    };

    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }

    const advisories: GitHubAdvisory[] = [];
    let url: string | null =
        `${GITHUB_API_ORIGIN}/repos/${repo}/security-advisories?state=published&per_page=100`;

    while (url) {
        const response = await fetchImpl(url, { headers });

        if (!response.ok) {
            const body = await response.text().catch(() => "");
            throw new Error(
                `GitHub API request failed (${response.status} ${response.statusText}): ${body.slice(0, 300)}`,
            );
        }

        const page: unknown = await response.json();

        if (!Array.isArray(page)) {
            throw new TypeError("GitHub API returned a non-array response for security advisories");
        }

        for (const item of page as GitHubAdvisory[]) {
            // Defense in depth: even though we query `?state=published`, never emit drafts,
            // embargoed reports, or withdrawn advisories.
            if (item.state !== "published" || !item.published_at || item.withdrawn_at) {
                continue;
            }

            advisories.push(item);
        }

        url = parseNextLink(response.headers.get("link"));
    }

    if (advisories.length === 0) {
        throw new Error(`GitHub API returned zero published security advisories for ${repo}`);
    }

    return advisories;
}

const FLOW_CONTAINERS = new Set(["root", "blockquote", "listItem"]);

/**
 * Turns raw HTML nodes into plain text so `mdxToMarkdown` escapes them instead of emitting
 * JSX-breaking markup such as `<uuid>` or `<AUTHENTIK_FULL_DOMAIN>`. Block-level HTML nodes
 * are wrapped in a paragraph so `toMarkdown` keeps flow spacing between sibling blocks.
 */
function textifyHTML(node: Nodes, inFlow = false): Nodes {
    if (node.type === "html") {
        const textNode = { type: "text" as const, value: node.value };

        return inFlow ? { type: "paragraph", children: [textNode] } : textNode;
    }

    if ("children" in node) {
        const childInFlow = FLOW_CONTAINERS.has(node.type);
        node.children = node.children.map((child) =>
            textifyHTML(child, childInFlow),
        ) as typeof node.children;
    }

    return node;
}

function plainText(node: Nodes): string {
    if ("value" in node && typeof node.value === "string") {
        return node.value;
    }

    if ("children" in node) {
        return node.children.map(plainText).join("");
    }

    return "";
}

function hasHeadingDepthOne(node: Nodes): boolean {
    if (node.type === "heading" && node.depth === 1) {
        return true;
    }

    if ("children" in node) {
        return node.children.some(hasHeadingDepthOne);
    }

    return false;
}

function shiftHeadings(node: Nodes, delta: number): void {
    if (node.type === "heading") {
        node.depth = Math.min(6, node.depth + delta) as Heading["depth"];
    }

    if ("children" in node) {
        for (const child of node.children) {
            shiftHeadings(child, delta);
        }
    }
}

function renderSummaryHeading(summary: string): string {
    const parsed = textifyHTML(fromMarkdown(summary)) as Root;
    const first = parsed.children[0];
    const children: PhrasingContent[] =
        first?.type === "paragraph" ? first.children : [{ type: "text", value: summary }];

    const heading: Heading = {
        type: "heading",
        depth: 2,
        children,
    };

    return toMarkdown(heading, MARKDOWN_OPTIONS).trim();
}

function renderDescription(description: string, summary: string): string {
    const normalized = description.replace(/\r\n?/g, "\n").trim();

    if (!normalized) return "";

    const tree = fromMarkdown(normalized);

    // Some older advisories repeat the summary as a leading heading in the description.
    const first = tree.children[0];

    if (
        first?.type === "heading" &&
        plainText(first).trim().toLowerCase() === summary.toLowerCase()
    ) {
        tree.children.shift();
    }

    // Keep the page's single H1 reserved for `# CVE / GHSA`.
    if (hasHeadingDepthOne(tree)) {
        shiftHeadings(tree, 2);
    }

    textifyHTML(tree);

    return toMarkdown(tree, MARKDOWN_OPTIONS).trim();
}

function extractCreditLogins(advisory: GitHubAdvisory): Array<string | null | undefined> {
    if (Array.isArray(advisory.credits_detailed)) {
        return advisory.credits_detailed
            .filter((credit) => Boolean(credit.state && VISIBLE_CREDIT_STATES.has(credit.state)))
            .map((credit) => credit.user?.login);
    }

    return (advisory.credits ?? []).map((credit) => credit.login);
}

function formatCredits(advisory: GitHubAdvisory): string | null {
    const rawLogins = extractCreditLogins(advisory);

    if (!rawLogins.length) return null;

    const seen = new Set<string>();
    const logins: string[] = [];

    for (const rawLogin of rawLogins) {
        const login = rawLogin?.trim();

        if (!login || !GITHUB_LOGIN_PATTERN.test(login) || seen.has(login)) {
            continue;
        }

        seen.add(login);
        logins.push(login);
    }

    if (!logins.length) return null;

    const links = logins.map((login) => `[@${login}](https://github.com/${login})`).join(", ");

    return `_Reported by ${links}_`;
}

/**
 * Renders one published GitHub security advisory as a Docusaurus `.mdx` page.
 */
export function renderAdvisory(advisory: GitHubAdvisory): string {
    if (advisory.state !== "published" || advisory.withdrawn_at) {
        throw new Error(`Advisory ${advisory.ghsa_id} is not published`);
    }

    if (!GHSA_ID_PATTERN.test(advisory.ghsa_id)) {
        throw new Error(`Invalid GHSA ID: "${advisory.ghsa_id}"`);
    }

    const publishedMatch = advisory.published_at
        ? DATE_PREFIX_PATTERN.exec(advisory.published_at)
        : null;

    if (!publishedMatch?.[1]) {
        throw new Error(`Advisory ${advisory.ghsa_id} has invalid published_at date`);
    }

    const publishedDate = publishedMatch[1];
    const cveId = advisory.cve_id?.trim() || null;

    if (cveId && !CVE_ID_PATTERN.test(cveId)) {
        throw new Error(`Advisory ${advisory.ghsa_id} has invalid CVE ID: "${cveId}"`);
    }

    const summary = advisory.summary.trim();

    if (!summary) {
        throw new Error(`Advisory ${advisory.ghsa_id} has an empty summary`);
    }

    const title = cveId ? `# ${cveId} / ${advisory.ghsa_id}` : `# ${advisory.ghsa_id}`;
    const credits = formatCredits(advisory);
    const summaryHeading = renderSummaryHeading(summary);
    const body = renderDescription(advisory.description ?? "", summary);

    const sections = [
        `---\npublished: "${publishedDate}"\n---`,
        title,
        credits,
        summaryHeading,
        body || null,
    ].filter((section): section is string => Boolean(section));

    return sections.join("\n\n") + "\n";
}

/**
 * Renders, formats with `oxfmt`, and writes any added or changed advisory pages into `targetDir`.
 */
export async function syncAdvisories(
    advisories: GitHubAdvisory[],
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
    const token = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
    const root = await resolveRepoRoot();
    const targetDir = join(root, ADVISORIES_DIR);

    logger.info(`Fetching published security advisories from ${repo}`);
    const advisories = await fetchPublishedAdvisories(repo, token);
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
