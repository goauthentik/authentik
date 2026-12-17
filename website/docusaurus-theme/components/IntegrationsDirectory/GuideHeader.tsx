import { Guide } from "./data.ts";
import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import Heading from "@theme/Heading";
import React, { ReactNode } from "react";

export interface GuideHeaderProps {
    guide: Guide;
    title: string;
    badges: ReactNode;
    actions: ReactNode;
}

/** An integration guide's header: the service icon, title, category, protocols and website. */
export const GuideHeader: React.FC<GuideHeaderProps> = ({ guide, title, badges, actions }) => (
    <header className={styles.guideHeader}>
        <IntegrationIcon slug={guide.slug} label={guide.label} className={styles.guideIcon} />

        <div className={styles.guideHeading}>
            <Link
                className={styles.guideCategory}
                to={`/?category=${encodeURIComponent(guide.category)}`}
            >
                {guide.categoryLabel}
            </Link>

            <Heading as="h1" className={styles.guideTitle}>
                {title}
            </Heading>
        </div>

        {actions ? <div className={styles.guideActions}>{actions}</div> : null}

        <div className={styles.guideMeta}>
            {guide.protocolLabels.map((protocol) => (
                <span key={protocol} className={`badge ${styles.guideProtocol}`}>
                    {protocol}
                </span>
            ))}
            {badges}
            {guide.website ? (
                <Link className={styles.guideWebsite} to={guide.website}>
                    {new URL(guide.website).hostname.replace(/^www\./, "")}
                </Link>
            ) : null}
        </div>
    </header>
);

export default GuideHeader;
