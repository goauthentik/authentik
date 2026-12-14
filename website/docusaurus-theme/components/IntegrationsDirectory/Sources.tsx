import { DOCS_URL } from "./data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import React from "react";

const SOURCES_URL = `${DOCS_URL}/users-sources/sources`;

interface SourceGroup {
    title: string;
    summary: string;
    href: string;
    examples: ReadonlyArray<readonly [label: string, path: string]>;
}

const GROUPS: readonly SourceGroup[] = [
    {
        title: "Social logins",
        summary: "Let users sign in with an account they already have.",
        href: `${SOURCES_URL}/social-logins/`,
        examples: [
            ["Google", "social-logins/google"],
            ["GitHub", "social-logins/github"],
            ["Entra ID", "social-logins/entra-id"],
            ["Discord", "social-logins/discord"],
        ],
    },
    {
        title: "Directory sync",
        summary: "Import users and groups from an existing directory.",
        href: `${SOURCES_URL}/directory-sync/active-directory/`,
        examples: [
            ["Active Directory", "directory-sync/active-directory"],
            ["FreeIPA", "directory-sync/freeipa"],
            ["JumpCloud", "directory-sync/jumpcloud"],
        ],
    },
    {
        title: "Protocols",
        summary: "Connect any identity provider that speaks a standard protocol.",
        href: `${SOURCES_URL}/`,
        examples: [
            ["LDAP", "protocols/ldap"],
            ["SAML", "protocols/saml"],
            ["OAuth", "protocols/oauth"],
            ["Kerberos", "protocols/kerberos"],
        ],
    },
];

/** Cards pointing at the source docs, for readers who want users to sign in _to_ authentik. */
export const Sources: React.FC = () => (
    <ul className={styles.sources}>
        {GROUPS.map(({ title, summary, href, examples }) => (
            <li key={title} className={styles.source}>
                <Link className={styles.sourceTitle} to={href}>
                    {title}
                    <span aria-hidden="true" className={styles.arrow}>
                        →
                    </span>
                </Link>
                <p className={styles.sourceSummary}>{summary}</p>
                <div className={styles.sourceLinks}>
                    {examples.map(([label, path]) => (
                        <Link key={path} className={styles.tag} to={`${SOURCES_URL}/${path}/`}>
                            {label}
                        </Link>
                    ))}
                </div>
            </li>
        ))}
    </ul>
);

export default Sources;
