import { Guide } from "../data.ts";
import { IntegrationsIcon } from "../IntegrationsTile/index.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import Heading from "@theme/Heading";
import clsx from "clsx";
import React, { ReactNode } from "react";

export interface IntegrationsGuideHeaderProps {
    guide: Guide;
    title: string;
    badges: ReactNode;
    actions: ReactNode;
}

/** An integration guide's header: navigation trail, service identity, badges and page actions. */
export const IntegrationsGuideHeader: React.FC<IntegrationsGuideHeaderProps> = ({
    guide,
    title,
    badges,
    actions,
}) => {
    const hasProtocols = guide.protocolLabels.length > 0;
    const hasSubline = hasProtocols || Boolean(guide.website);

    return (
        <header className={styles.guideHeader}>
            <nav
                className={clsx("text--semibold", styles.guideNav)}
                aria-label="Integrations navigation"
            >
                <Link className={styles.guideBack} to="/">
                    <svg className={styles.guideBackIcon} viewBox="0 0 16 16" aria-hidden="true">
                        <path
                            d="M12.5 8H3.5M7.5 4 3.5 8l4 4"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.5"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                        />
                    </svg>
                    <span>All integrations</span>
                </Link>
                <svg className={styles.guideNavSep} viewBox="0 0 16 16" aria-hidden="true">
                    <path
                        d="M6 3.5 10.5 8 6 12.5"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                    />
                </svg>
                <Link
                    className={styles.guideCategory}
                    to={`/?category=${encodeURIComponent(guide.category)}`}
                >
                    {guide.categoryLabel}
                </Link>
            </nav>

            <div className={styles.guideIdentity}>
                <IntegrationsIcon
                    slug={guide.slug}
                    label={guide.label}
                    className={styles.guideIcon}
                    loading="eager"
                />
                <div className={styles.guideHeading}>
                    <Heading as="h1" className={styles.guideTitle}>
                        {title}
                    </Heading>
                    {hasSubline ? (
                        <div className={styles.guideSubline}>
                            {hasProtocols ? (
                                <span className="text--normal">
                                    {guide.protocolLabels.join(" · ")}
                                </span>
                            ) : null}
                            {hasProtocols && guide.website ? (
                                <span className={styles.guideSublineSep} aria-hidden="true" />
                            ) : null}
                            {guide.website ? (
                                <Link
                                    className={clsx("text--semibold", styles.guideWebsite)}
                                    to={guide.website}
                                >
                                    <span>
                                        {new URL(guide.website).hostname.replace(/^www\./, "")}
                                    </span>
                                    <svg
                                        className={styles.guideExternalIcon}
                                        viewBox="0 0 16 16"
                                        aria-hidden="true"
                                    >
                                        <path
                                            d="M6 3.5h6.5V10M12.5 3.5 5 11"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="1.5"
                                            strokeLinecap="round"
                                            strokeLinejoin="round"
                                        />
                                    </svg>
                                </Link>
                            ) : null}
                        </div>
                    ) : null}
                </div>
            </div>

            {badges || actions ? (
                <div className={styles.guideBar}>
                    <div className={styles.guideMeta}>{badges}</div>
                    {actions ? <div className={styles.guideActions}>{actions}</div> : null}
                </div>
            ) : null}
        </header>
    );
};

export default IntegrationsGuideHeader;
