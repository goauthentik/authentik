/**
 * @file GitHub Security Advisories API client and publish-state filter.
 */

const GITHUB_API_ORIGIN = "https://api.github.com";
const GITHUB_API_VERSION = "2026-03-10";

const REPO_PATTERN = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const NEXT_LINK_PATTERN = /<([^>]+)>;\s*rel="next"/;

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

export interface GitHubAdvisoryUser {
    login?: string | null;
}

export interface GitHubAdvisory {
    ghsa_id: string;
    cve_id: string | null;
    summary: string;
    description: string | null;
    state: string;
    publisher?: GitHubAdvisoryUser | null;
    published_at: string | null;
    closed_at?: string | null;
    withdrawn_at: string | null;
    credits?: GitHubAdvisoryCredit[] | null;
    credits_detailed?: GitHubAdvisoryDetailedCredit[] | null;
}

export interface PublishedAdvisory extends GitHubAdvisory {
    state: "published";
    publisher: GitHubAdvisoryUser;
    published_at: string;
    closed_at?: null;
    withdrawn_at: null;
}

export interface FetchAdvisoriesOptions {
    /**
     * Unprivileged token (e.g. default `GITHUB_TOKEN` with `contents: read`) used to fetch the
     * publicly visible advisory allowlist.
     */
    publicToken?: string;
    /**
     * Optional token with `repository_advisories: read` used to enrich publicly visible
     * advisories with `credits_detailed` (including `pending` credits). Every advisory returned
     * with this token is intersected with the unprivileged public allowlist.
     */
    privilegedToken?: string;
}

/**
 * Single source of truth deciding whether a GitHub advisory is publicly published
 * and eligible to be written into the docs.
 */
export function isPublishedAdvisory(
    advisory: GitHubAdvisory,
    now = Date.now(),
): advisory is PublishedAdvisory {
    if (
        advisory.state !== "published" ||
        !advisory.published_at?.trim() ||
        !advisory.publisher ||
        advisory.withdrawn_at ||
        advisory.closed_at
    ) {
        return false;
    }

    const publishedMs = Date.parse(advisory.published_at);

    return Number.isFinite(publishedMs) && publishedMs <= now;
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

async function fetchAdvisoryPages(
    repo: string,
    token: string | undefined,
    fetchImpl: typeof fetch,
): Promise<PublishedAdvisory[]> {
    const headers: Record<string, string> = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": "authentik-sync-advisories",
    };

    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }

    const advisories: PublishedAdvisory[] = [];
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
            if (isPublishedAdvisory(item)) {
                advisories.push(item);
            }
        }

        url = parseNextLink(response.headers.get("link"));
    }

    if (advisories.length === 0) {
        throw new Error(`GitHub API returned zero published security advisories for ${repo}`);
    }

    return advisories;
}

/**
 * Fetches all published, non-withdrawn security advisories for a GitHub repository.
 * When `privilegedToken` is provided, results are intersected against the unprivileged public
 * fetch so an embargoed or draft advisory can never be emitted even if the privileged API
 * misreports its state.
 */
export async function fetchPublishedAdvisories(
    repo: string,
    options: FetchAdvisoriesOptions = {},
    fetchImpl: typeof fetch = fetch,
): Promise<PublishedAdvisory[]> {
    if (!REPO_PATTERN.test(repo)) {
        throw new Error(`Invalid repository "${repo}": expected "<owner>/<name>"`);
    }

    const { publicToken, privilegedToken } = options;

    if (publicToken && privilegedToken && publicToken === privilegedToken) {
        throw new Error("publicToken and privilegedToken must be distinct tokens");
    }

    const publicAdvisories = await fetchAdvisoryPages(repo, publicToken, fetchImpl);

    if (!privilegedToken) {
        return publicAdvisories;
    }

    const publicIds = new Set(publicAdvisories.map((advisory) => advisory.ghsa_id));
    const privilegedAdvisories = await fetchAdvisoryPages(repo, privilegedToken, fetchImpl);
    const verified = privilegedAdvisories.filter((advisory) => publicIds.has(advisory.ghsa_id));

    if (verified.length === 0) {
        throw new Error(`No privileged advisories matched the public allowlist for ${repo}`);
    }

    return verified;
}
