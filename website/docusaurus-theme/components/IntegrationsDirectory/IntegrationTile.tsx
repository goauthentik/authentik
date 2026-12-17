import { Integration } from "./data.ts";
import { iconFiles } from "./icons.ts";
import styles from "./IntegrationTile.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React from "react";

// Laid out as icons/<slug>/{icon,logo}_{light,dark}.<svg|png>.
const ICON_BASE_URL = "https://integration-icons.goauthentik.io/icons";

export interface IntegrationIconProps {
    slug: string;
    label: string;
    className?: string;
    loading?: "eager" | "lazy";
}

/**
 * Brand icon that stays legible in both themes: the brand's own dark variant when
 * it has one, otherwise an inverted copy of a mostly-dark icon.
 */
export const IntegrationIcon: React.FC<IntegrationIconProps> = ({
    slug,
    label,
    className,
    loading = "lazy",
}) => {
    const files = iconFiles[slug];

    if (!files) {
        return (
            <span
                className={clsx("text--bold", styles.icon, styles.monogram, className)}
                aria-hidden="true"
            >
                {label.charAt(0)}
            </span>
        );
    }

    return (
        <span className={clsx(styles.icon, className)} aria-hidden="true">
            <img
                className={clsx(files.dark && styles.lightOnly, files.invert && styles.invert)}
                src={`${ICON_BASE_URL}/${slug}/${files.light}`}
                alt=""
                loading={loading}
                decoding="async"
            />
            {files.dark ? (
                <img
                    className={styles.darkOnly}
                    src={`${ICON_BASE_URL}/${slug}/${files.dark}`}
                    alt=""
                    loading={loading}
                    decoding="async"
                />
            ) : null}
        </span>
    );
};

/** `view-transition-name` values must be unique, valid identifiers. */
function transitionName(scope: string, slug: string): string {
    return `ak-${scope}-${slug}`.replace(/[^a-z0-9-]/gi, "-");
}

export interface IntegrationTileProps {
    integration: Integration;
    /** Section the tile is rendered in, to keep its transition name unique. */
    scope: string;
}

export const IntegrationTile: React.FC<IntegrationTileProps> = ({ integration, scope }) => (
    <li style={{ viewTransitionName: transitionName(scope, integration.slug) }}>
        <Link className={styles.tile} to={integration.href}>
            <IntegrationIcon slug={integration.slug} label={integration.label} />
            <span className={styles.tileBody}>
                <span className={clsx("text--semibold", styles.label)}>{integration.label}</span>
                {integration.protocolLabels.length ? (
                    <span className={clsx("text--truncate", styles.protocols)}>
                        {integration.protocolLabels.join(" · ")}
                    </span>
                ) : null}
            </span>
        </Link>
    </li>
);
