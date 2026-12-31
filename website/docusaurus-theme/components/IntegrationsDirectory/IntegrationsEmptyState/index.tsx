import { IntegrationsContribute } from "../IntegrationsContribute/index.tsx";
import styles from "./styles.module.css";

import Heading from "@theme/Heading";
import clsx from "clsx";
import React from "react";

export interface IntegrationsEmptyStateProps {
    query: string;
    onClear: () => void;
}

/**
 * Shown when no guide matches: the hub's spoke, leading nowhere yet, and an invitation to write the
 * guide.
 */
export const IntegrationsEmptyState: React.FC<IntegrationsEmptyStateProps> = ({
    query,
    onClear,
}) => (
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
            {query.trim()
                ? `No integration matches “${query.trim()}”`
                : "No integration matches these filters"}
        </Heading>
        <p className={styles.emptyText}>Check the spelling, or try a shorter name.</p>

        {/* Not "Clear filters": the bar already has a button by that name, and two controls
            with one name are indistinguishable in a reader's list. */}
        <button
            type="button"
            className={clsx("button button--link", styles.clearFilters)}
            onClick={onClear}
        >
            Show all integrations
        </button>

        <IntegrationsContribute stacked />
    </div>
);
