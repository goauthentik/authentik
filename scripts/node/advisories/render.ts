/**
 * @file Renders a published GitHub security advisory into a Docusaurus `.mdx` page.
 */

import { type GitHubAdvisory, isPublishedAdvisory } from "./github.ts";

import type { Heading, Nodes, PhrasingContent, Root } from "mdast";
import { fromMarkdown } from "mdast-util-from-markdown";
import { mdxToMarkdown } from "mdast-util-mdx";
import { type Options as ToMarkdownOptions, toMarkdown } from "mdast-util-to-markdown";

const GHSA_ID_PATTERN = /^GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}$/;
const CVE_ID_PATTERN = /^CVE-\d{4}-\d{4,}$/;
const DATE_PREFIX_PATTERN = /^(\d{4}-\d{2}-\d{2})/;
const GITHUB_LOGIN_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/;

const FLOW_CONTAINERS = new Set(["root", "blockquote", "listItem"]);
const VISIBLE_CREDIT_STATES = new Set(["accepted", "pending"]);

const MARKDOWN_OPTIONS: ToMarkdownOptions = {
    bullet: "-",
    emphasis: "_",
    rule: "-",
    extensions: [mdxToMarkdown()],
};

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
    if (!isPublishedAdvisory(advisory)) {
        throw new Error(`Advisory ${advisory.ghsa_id} is not published`);
    }

    if (!GHSA_ID_PATTERN.test(advisory.ghsa_id)) {
        throw new Error(`Invalid GHSA ID: "${advisory.ghsa_id}"`);
    }

    const publishedMatch = DATE_PREFIX_PATTERN.exec(advisory.published_at);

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
