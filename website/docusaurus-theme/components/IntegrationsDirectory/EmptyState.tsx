import { PROTOCOLS } from "./data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import Heading from "@theme/Heading";
import React from "react";

/** Providers suggested when nothing matches, most widely supported first. */
const SUGGESTED = ["oidc", "saml", "ldap", "proxy"];

export interface EmptyStateProps {
    query: string;
    onClear: () => void;
}

/** Shown when no guide matches: the hub's spoke, leading nowhere yet. */
export const EmptyState: React.FC<EmptyStateProps> = ({ query, onClear }) => (
    <div className={styles.empty}>
        <svg className={styles.emptyArt} viewBox="0 0 200 64" aria-hidden="true">
            <image href="https://goauthentik.io/img/icon.svg" x="8" y="8" width="48" height="48" />
            <line className={styles.emptySpoke} x1="66" y1="32" x2="146" y2="32" />
            <circle className={styles.emptyNode} cx="168" cy="32" r="20" />
            <text className={styles.emptyMark} x="168" y="38" textAnchor="middle">
                ?
            </text>
        </svg>

        <Heading as="h2" className={styles.emptyTitle}>
            {query.trim() ? `No guide for “${query.trim()}” yet` : "No guide matches these filters"}
        </Heading>
        <p className={styles.emptyText}>
            A missing guide rarely means a missing integration. If the service supports one of these
            protocols, set it up with the matching provider.
        </p>

        <div className={styles.emptyProviders}>
            {PROTOCOLS.filter(({ id }) => SUGGESTED.includes(id)).map(({ id, label, docs }) => (
                <Link key={id} className={styles.chip} to={docs}>
                    {label}
                </Link>
            ))}
        </div>

        <button type="button" className={styles.clear} onClick={onClear}>
            Clear filters
        </button>
    </div>
);
