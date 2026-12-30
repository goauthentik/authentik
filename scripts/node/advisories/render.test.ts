import assert from "node:assert/strict";
import { describe, it } from "node:test";

import type { GitHubAdvisory } from "./github.ts";
import { renderAdvisory } from "./render.ts";

function makeAdvisory(overrides: Partial<GitHubAdvisory> = {}): GitHubAdvisory {
    return {
        ghsa_id: "GHSA-aaaa-bbbb-cccc",
        cve_id: "CVE-2026-12345",
        summary: "Example vulnerability summary",
        description: "### Summary\n\nSomething went wrong.\n",
        state: "published",
        publisher: { login: "octocat" },
        published_at: "2026-07-15T14:30:00Z",
        closed_at: null,
        withdrawn_at: null,
        credits: [{ login: "alice", type: "reporter" }],
        ...overrides,
    };
}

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

    it("rejects unpublished, withdrawn, closed, or malformed advisories", () => {
        assert.throws(() => renderAdvisory(makeAdvisory({ state: "draft" })), /not published/i);
        assert.throws(
            () => renderAdvisory(makeAdvisory({ withdrawn_at: "2026-08-01T00:00:00Z" })),
            /not published/i,
        );
        assert.throws(
            () => renderAdvisory(makeAdvisory({ closed_at: "2026-08-01T00:00:00Z" })),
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
