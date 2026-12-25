import { DOCS_URL } from "../data.ts";
import sectionStyles from "../styles.module.css";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import Heading from "@theme/Heading";
import clsx from "clsx";
import React from "react";

const SOURCES_URL = `${DOCS_URL}/users-sources/sources`;

interface SourceGroup {
    title: string;
    summary: string;
    href: string;
}

const GROUPS: readonly SourceGroup[] = [
    {
        title: "Social logins",
        summary: "Let users sign in with an account they already have.",
        href: `${SOURCES_URL}/social-logins/`,
    },
    {
        title: "Directory sync",
        summary: "Import users and groups from an existing directory.",
        href: `${SOURCES_URL}/directory-sync/active-directory/`,
    },
    {
        title: "Protocols",
        summary: "Connect any identity provider that speaks a standard protocol.",
        href: `${SOURCES_URL}/`,
    },
];

/** Cards pointing at the source docs, for readers who want users to sign in _to_ authentik. */
export const IntegrationsSources: React.FC = () => (
    <section className={sectionStyles.section}>
        <Heading as="h2" id="sources-and-directories" className={sectionStyles.heading}>
            Sources and directories
        </Heading>
        <p className={sectionStyles.sectionLead}>
            To let users sign in to authentik with an account they already have, set up a source
            instead.
        </p>
        {/* `clean-list` removes the markers, and with them the list semantics in Safari. */}
        <ul
            role="list"
            className={clsx("clean-list margin-top--md margin-bottom--none", styles.sources)}
        >
            {GROUPS.map(({ title, summary, href }) => (
                <li key={title}>
                    <Link className={styles.source} to={href}>
                        <span className={clsx("text--bold", styles.sourceTitle)}>
                            {title}
                            <svg className={styles.arrow} viewBox="0 0 16 16" aria-hidden="true">
                                <path
                                    d="M3 8h9.5M8.5 3.5 13 8l-4.5 4.5"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="1.5"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                />
                            </svg>
                        </span>
                        <span className={styles.sourceSummary}>{summary}</span>
                    </Link>
                </li>
            ))}
        </ul>
    </section>
);

export default IntegrationsSources;
