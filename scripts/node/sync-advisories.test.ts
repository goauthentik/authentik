import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
    fetchPublishedAdvisories,
    type GitHubAdvisory,
    parseNextLink,
    renderAdvisory,
} from "./sync-advisories.ts";

function makeAdvisory(overrides: Partial<GitHubAdvisory> = {}): GitHubAdvisory {
    return {
        ghsa_id: "GHSA-aaaa-bbbb-cccc",
        cve_id: "CVE-2026-12345",
        summary: "Example vulnerability summary",
        description: "### Summary\n\nSomething went wrong.\n",
        state: "published",
        published_at: "2026-07-15T14:30:00Z",
        withdrawn_at: null,
        credits: [{ login: "alice", type: "reporter" }],
        ...overrides,
    };
}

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

describe("renderAdvisory", () => {
    it("renders CVE + GHSA heading, credits, summary, and description", () => {
        const output = renderAdvisory(
            makeAdvisory({
                credits: [
                    { login: "alice", type: "reporter" },
                    { login: "bob", type: "finder" },
                    { login: "alice", type: "analyst" },
                ],
            }),
        );

        assert.equal(
            output,
            [
                "---",
                'published: "2026-07-15"',
                "---",
                "",
                "# CVE-2026-12345 / GHSA-aaaa-bbbb-cccc",
                "",
                "_Reported by [@alice](https://github.com/alice), [@bob](https://github.com/bob)_",
                "",
                "## Example vulnerability summary",
                "",
                "### Summary",
                "",
                "Something went wrong.",
                "",
            ].join("\n"),
        );
    });

    it("omits CVE prefix and credits when absent", () => {
        const output = renderAdvisory(makeAdvisory({ cve_id: null, credits: [] }));

        assert.match(output, /^# GHSA-aaaa-bbbb-cccc$/m);
        assert.doesNotMatch(output, /_Reported by/);
    });

    it("includes accepted and pending credits from credits_detailed while excluding declined", () => {
        const output = renderAdvisory(
            makeAdvisory({
                credits: [{ login: "should-be-ignored", type: "reporter" }],
                credits_detailed: [
                    { user: { login: "alice" }, type: "reporter", state: "accepted" },
                    { user: { login: "bob" }, type: "finder", state: "pending" },
                    { user: { login: "carol" }, type: "analyst", state: "declined" },
                    { user: { login: "bob" }, type: "reporter", state: "pending" },
                ],
            }),
        );

        assert.match(
            output,
            /^_Reported by \[@alice]\(https:\/\/github\.com\/alice\), \[@bob]\(https:\/\/github\.com\/bob\)_$/m,
        );
        assert.doesNotMatch(output, /carol|should-be-ignored/);
    });

    it("omits credits when every credits_detailed entry is declined", () => {
        const output = renderAdvisory(
            makeAdvisory({
                credits: [{ login: "carol", type: "reporter" }],
                credits_detailed: [
                    { user: { login: "carol" }, type: "reporter", state: "declined" },
                ],
            }),
        );

        assert.doesNotMatch(output, /_Reported by/);
    });

    it("escapes JSX-unsafe HTML tags, braces, and comments while preserving code blocks", () => {
        const output = renderAdvisory(
            makeAdvisory({
                summary: "`UserSourceConnection.user` and <tag> in {scope}",
                description: [
                    "### Workarounds\r\n",
                    "Use <uuid> and https://<AUTHENTIK_FULL_DOMAIN>/path and {expr}.\r\n",
                    "<!-- hidden -->\r\n",
                    "```html\r\n<script>alert(1)</script>\r\n```\r\n",
                ].join("\r\n"),
            }),
        );

        assert.match(output, /## `UserSourceConnection\.user` and \\<tag> in \\\{scope}/);
        assert.match(output, /^### Workarounds\n\nUse \\<uuid>/m);
        assert.match(output, /\\<AUTHENTIK_FULL_DOMAIN>/);
        assert.match(output, /\\\{expr}/);
        assert.match(output, /^\\<!-- hidden -->$/m);
        assert.match(output, /^```html\n<script>alert\(1\)<\/script>\n```$/m);
    });

    it("drops a duplicate leading heading that repeats the summary", () => {
        const output = renderAdvisory(
            makeAdvisory({
                summary: "Password authentication bypass",
                description: "## Password authentication bypass\n\n### Summary\n\nDetails here.\n",
            }),
        );

        assert.equal(output.match(/Password authentication bypass/g)?.length, 1);
        assert.match(output, /^### Summary$/m);
    });

    it("shifts description headings when the body contains an H1", () => {
        const output = renderAdvisory(
            makeAdvisory({
                description: "# Top section\n\n## Nested section\n\nBody.\n",
            }),
        );

        assert.match(output, /^### Top section$/m);
        assert.match(output, /^#### Nested section$/m);
    });

    it("rejects unpublished, withdrawn, or malformed advisories", () => {
        assert.throws(() => renderAdvisory(makeAdvisory({ state: "draft" })), /not published/i);
        assert.throws(
            () => renderAdvisory(makeAdvisory({ withdrawn_at: "2026-08-01T00:00:00Z" })),
            /not published/i,
        );
        assert.throws(
            () => renderAdvisory(makeAdvisory({ ghsa_id: "../../etc/passwd" })),
            /Invalid GHSA ID/,
        );
        assert.throws(
            () => renderAdvisory(makeAdvisory({ cve_id: "not-a-cve" })),
            /invalid CVE ID/i,
        );
    });
});

describe("fetchPublishedAdvisories", () => {
    it("paginates through Link headers and filters out non-published entries", async () => {
        const requests: string[] = [];
        const page1 = [
            makeAdvisory({ ghsa_id: "GHSA-1111-2222-3333" }),
            makeAdvisory({ ghsa_id: "GHSA-4444-5555-6666", state: "draft" }),
            makeAdvisory({
                ghsa_id: "GHSA-7777-8888-9999",
                withdrawn_at: "2026-08-01T00:00:00Z",
            }),
        ];
        const page2 = [makeAdvisory({ ghsa_id: "GHSA-aaaa-bbbb-cccc" })];

        const fakeFetch: typeof fetch = async (input) => {
            const url = String(input);
            requests.push(url);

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
