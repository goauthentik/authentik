import { PROTOCOLS } from "./data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import React from "react";

/** One card per provider type, for services that have no guide of their own. */
export const ProviderCards: React.FC = () => (
    <ul className={styles.providers}>
        {PROTOCOLS.filter(({ id }) => id !== "wsfed").map(({ id, label, docs, summary }) => (
            <li key={id}>
                <Link className={styles.provider} to={docs}>
                    <span className={styles.providerName}>{label}</span>
                    <span className={styles.providerSummary}>{summary}</span>
                </Link>
            </li>
        ))}
    </ul>
);

export default ProviderCards;
