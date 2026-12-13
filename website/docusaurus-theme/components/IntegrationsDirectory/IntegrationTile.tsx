import { Integration, PROTOCOL_LABELS } from "./data.ts";
import { IconFiles, iconFiles } from "./icons.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React from "react";

// Preview build of goauthentik/icons-temp#1, laid out as icons/<slug>/<file>.
const ICON_BASE_URL = "https://deploy-preview-1--authentik-icons.netlify.app/icons";

/**
 * OVERRIDE: goauthentik/icons-temp#1 ships these slugs with `icon` and `dark_icon`
 * swapped, because Dashboard Icons' metadata labels their variants backwards (for
 * `linear`, its "dark" entry is the white icon). The upstream fix, a swap list in
 * `fetch.py`, isn't in the deployed preview yet. Delete these entries once it is,
 * or `linear` and the others render white-on-white in light mode.
 */
const ICON_OVERRIDES: Readonly<Record<string, IconFiles>> = {
    anthropic: { light: "dark_icon.svg", dark: "icon.svg" },
    linear: { light: "dark_icon.svg", dark: "icon.svg" },
    opencloud: { light: "dark_icon.svg", dark: "icon.svg" },
    portainer: { light: "dark_icon.svg", dark: "icon.svg" },
};

export interface IntegrationIconProps {
    slug: string;
    label: string;
    className?: string;
}

/**
 * Brand icon that stays legible in both themes: the brand's own dark variant when
 * it has one, otherwise an inverted copy of a mostly-dark icon.
 */
export const IntegrationIcon: React.FC<IntegrationIconProps> = ({ slug, label, className }) => {
    const files = ICON_OVERRIDES[slug] ?? iconFiles[slug];

    if (!files) {
        return (
            <span className={clsx(styles.icon, styles.monogram, className)} aria-hidden="true">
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
                loading="lazy"
                decoding="async"
            />
            {files.dark ? (
                <img
                    className={styles.darkOnly}
                    src={`${ICON_BASE_URL}/${slug}/${files.dark}`}
                    alt=""
                    loading="lazy"
                    decoding="async"
                />
            ) : null}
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
