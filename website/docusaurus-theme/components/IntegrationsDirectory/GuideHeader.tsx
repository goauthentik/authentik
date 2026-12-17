import { Guide } from "./data.ts";
import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import buttonStyles from "#components/MarkdownPageActions.module.css";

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
        <span className={styles.guideIconTile}>
            <IntegrationIcon slug={guide.slug} label={guide.label} className={styles.guideIcon} />
        </span>

        <div className={styles.guideBody}>
            <p className={styles.guideCategory}>
                <Link to={`/?category=${encodeURIComponent(guide.category)}`}>
                    {guide.categoryLabel}
                </Link>
            </p>

            <Heading as="h1" className={styles.guideTitle}>
                {title}
            </Heading>

            <div className={styles.guideMeta}>
                {guide.protocolLabels.map((protocol) => (
                    <span key={protocol} className={styles.guideChip}>
                        {protocol} provider
                    </span>
                ))}
                {badges}
            </div>
        </div>

        <div className={styles.guideActions}>
            {guide.website ? (
                <Link className={buttonStyles.button} to={guide.website}>
                    {/* The theme's external link icon, styled like the Markdown button's icon. */}
                    <svg className={buttonStyles.icon} aria-hidden="true">
                        <use href="#theme-svg-external-link" />
                    </svg>
                    {new URL(guide.website).hostname.replace(/^www\./, "")}
                </Link>
            ) : null}
            {actions}
        </div>
    </header>
);

export default GuideHeader;
