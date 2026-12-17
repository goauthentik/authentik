import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
    fetchPublishedAdvisories,
    type GitHubAdvisory,
    isPublishedAdvisory,
    parseNextLink,
} from "./github.ts";

function makeAdvisory(overrides: Partial<GitHubAdvisory> = {}): GitHubAdvisory {
    return {
        ghsa_id: "GHSA-aaaa-bbbb-cccc",
        cve_id: "CVE-2026-12345",
        summary: "Example vulnerability summary",
        description: "### Summary\n\nSomething went wrong.\n",
        state: "published",
        published_at: "2026-07-15T14:30:00Z",
        closed_at: null,
        withdrawn_at: null,
        credits: [{ login: "alice", type: "reporter" }],
        ...overrides,
    };
}

describe("isPublishedAdvisory", () => {
    it("accepts published advisories without withdrawn_at or closed_at", () => {
        assert.equal(isPublishedAdvisory(makeAdvisory()), true);
    });

    it("rejects draft, triage, closed, withdrawn, and undated advisories", () => {
        assert.equal(isPublishedAdvisory(makeAdvisory({ state: "draft" })), false);
        assert.equal(isPublishedAdvisory(makeAdvisory({ state: "triage" })), false);
        assert.equal(isPublishedAdvisory(makeAdvisory({ state: "closed" })), false);
        assert.equal(isPublishedAdvisory(makeAdvisory({ published_at: null })), false);
        assert.equal(
            isPublishedAdvisory(makeAdvisory({ withdrawn_at: "2026-08-01T00:00:00Z" })),
            false,
        );
        assert.equal(
            isPublishedAdvisory(makeAdvisory({ closed_at: "2026-08-01T00:00:00Z" })),
            false,
        );
    });
});

describe("parseNextLink", () => {
    it("extracts the rel=next URL on api.github.com", () => {
        const header =
            '<https://api.github.com/repos/goauthentik/authentik/security-advisories?page=2>; rel="next", <https://api.github.com/repos/goauthentik/authentik/security-advisories?page=3>; rel="last"';

        assert.equal(
            parseNextLink(header),
            "https://api.github.com/repos/goauthentik/authentik/security-advisories?page=2",
        );
    });

    it("returns null when no next link exists", () => {
        assert.equal(parseNextLink(null), null);
        assert.equal(parseNextLink('<https://api.github.com/repos/a/b?page=1>; rel="prev"'), null);
    });

    it("rejects pagination links pointing to another origin", () => {
        assert.throws(
            () => parseNextLink('<https://evil.example/advisories?page=2>; rel="next"'),
            /unexpected origin/i,
        );
    });
});

describe("fetchPublishedAdvisories", () => {
    it("paginates through Link headers and filters out non-published entries", async () => {
        const requests: string[] = [];
        const apiVersions: Array<string | undefined> = [];
        const page1 = [
            makeAdvisory({ ghsa_id: "GHSA-1111-2222-3333" }),
            makeAdvisory({ ghsa_id: "GHSA-4444-5555-6666", state: "draft" }),
            makeAdvisory({ ghsa_id: "GHSA-5555-6666-7777", state: "triage" }),
            makeAdvisory({
                ghsa_id: "GHSA-7777-8888-9999",
                withdrawn_at: "2026-08-01T00:00:00Z",
            }),
            makeAdvisory({
                ghsa_id: "GHSA-8888-9999-aaaa",
                closed_at: "2026-08-01T00:00:00Z",
            }),
        ];
        const page2 = [makeAdvisory({ ghsa_id: "GHSA-aaaa-bbbb-cccc" })];

        const fakeFetch: typeof fetch = async (input, init) => {
            const url = String(input);
            requests.push(url);
            apiVersions.push(
                (init?.headers as Record<string, string> | undefined)?.["X-GitHub-Api-Version"],
            );

            if (requests.length === 1) {
                return new Response(JSON.stringify(page1), {
                    status: 200,
                    headers: {
                        "content-type": "application/json",
                        "link": '<https://api.github.com/repos/goauthentik/authentik/security-advisories?state=published&per_page=100&page=2>; rel="next"',
                    },
                });
            }

            return new Response(JSON.stringify(page2), {
                status: 200,
                headers: { "content-type": "application/json" },
            });
        };

        const advisories = await fetchPublishedAdvisories(
            "goauthentik/authentik",
            undefined,
            fakeFetch,
        );

        assert.equal(requests.length, 2);
        assert.deepEqual(apiVersions, ["2026-03-10", "2026-03-10"]);
        assert.deepEqual(
            advisories.map((a) => a.ghsa_id),
            ["GHSA-1111-2222-3333", "GHSA-aaaa-bbbb-cccc"],
        );
    });

    it("fails when the API returns zero published advisories", async () => {
        const fakeFetch: typeof fetch = async () =>
            new Response(JSON.stringify([]), {
                status: 200,
                headers: { "content-type": "application/json" },
            });

        await assert.rejects(
            () => fetchPublishedAdvisories("goauthentik/authentik", undefined, fakeFetch),
            /zero published security advisories/i,
        );
    });
});
