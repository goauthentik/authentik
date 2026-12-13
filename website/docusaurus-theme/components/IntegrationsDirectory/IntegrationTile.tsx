import { Integration, PROTOCOL_LABELS } from "./data.ts";
import { iconFiles } from "./icons.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React from "react";

// Preview build of goauthentik/icons-temp#1, laid out as icons/<slug>/icon.<ext>.
const ICON_BASE_URL = "https://deploy-preview-1--authentik-icons.netlify.app/icons";

export interface IntegrationIconProps {
    slug: string;
    label: string;
    className?: string;
    style?: React.CSSProperties;
}

/**
 * Brand icon on a light chip.
 *
 * Most brands ship no dark-background variant, so the chip stays light in both
 * themes instead of swapping icons per theme.
 */
export const IntegrationIcon: React.FC<IntegrationIconProps> = ({
    slug,
    label,
    className,
    style,
}) => {
    const file = iconFiles[slug];

    return (
        <span className={clsx(styles.chip, className)} style={style} aria-hidden="true">
            {file ? (
                <img
                    src={`${ICON_BASE_URL}/${slug}/${file}`}
                    alt=""
                    width={28}
                    height={28}
                    loading="lazy"
                    decoding="async"
                />
            ) : (
                <span className={styles.monogram}>{label.charAt(0)}</span>
            )}
        </span>
    );
};

const TestedMark: React.FC = () => (
    <svg className={styles.tested} viewBox="0 0 16 16" role="img" aria-label="Tested by authentik">
        <title>Tested by the authentik team</title>
        <path
            d="M8 1 2.5 3v4.2c0 3.3 2.3 6.3 5.5 7.3 3.2-1 5.5-4 5.5-7.3V3L8 1Zm-1 9.6L4.6 8.2l1-1L7 8.6l3.4-3.4 1 1L7 10.6Z"
            fill="currentColor"
        />
    </svg>
);

export const IntegrationTile: React.FC<{ integration: Integration }> = ({ integration }) => (
    <li>
        <Link className={styles.tile} to={integration.href}>
            <IntegrationIcon slug={integration.slug} label={integration.label} />
            <span className={styles.tileBody}>
                <span className={styles.tileName}>
                    <span className={styles.label}>{integration.label}</span>
                    {integration.tested ? <TestedMark /> : null}
                </span>
                {integration.protocols.length ? (
                    <span className={styles.tags}>
                        {integration.protocols.map((id) => (
                            <span key={id} className={styles.tag}>
                                {PROTOCOL_LABELS.get(id) ?? id}
                            </span>
                        ))}
                    </span>
                ) : null}
            </span>
        </Link>
    </li>
);
