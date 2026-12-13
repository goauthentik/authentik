import { byPopularity, PROTOCOLS, useIntegrations } from "./data.ts";
import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import React from "react";

/** Icons previewed per provider. */
const PREVIEW = 4;

/**
 * One row per provider type, for services without a guide: what it is for, and
 * which guides already use it.
 */
export const ProviderList: React.FC = () => {
    const integrations = useIntegrations();

    return (
        <ul className={styles.providers}>
            {PROTOCOLS.filter(({ id }) => id !== "wsfed").map(({ id, label, docs, summary }) => {
                const using = integrations.filter((integration) =>
                    integration.protocols.includes(id),
                );
                const preview = [...using].sort(byPopularity).slice(0, PREVIEW);

                return (
                    <li key={id}>
                        <Link className={styles.provider} to={docs}>
                            <span className={styles.providerName}>{label}</span>
                            <span className={styles.providerSummary}>{summary}</span>
                            <span className={styles.providerUsage}>
                                {preview.length ? (
                                    <span className={styles.providerIcons}>
                                        {preview.map((integration) => (
                                            <IntegrationIcon
                                                key={integration.slug}
                                                slug={integration.slug}
                                                label={integration.label}
                                                className={styles.providerIcon}
                                            />
                                        ))}
                                    </span>
                                ) : null}
                                <span className={styles.providerCount}>
                                    {using.length
                                        ? `${using.length} ${using.length === 1 ? "guide" : "guides"}`
                                        : "No guides yet"}
                                </span>
                            </span>
                        </Link>
                    </li>
                );
            })}
        </ul>
    );
};

export default ProviderList;
