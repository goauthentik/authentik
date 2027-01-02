import { Integration } from "../data.ts";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import { ThemedComponent } from "@docusaurus/theme-common";
import clsx from "clsx";
import React, { useCallback, useState } from "react";

// Built from https://github.com/goauthentik/integration-icons, which serves these URLs as SVG or PNG.
const ICON_BASE_URL = "https://integration-icons.goauthentik.io/icons";

export interface IntegrationsIconProps {
    slug: string;
    label: string;
    /** Icon path without the `/<theme>.svg` suffix, in place of the integration icons CDN. */
    icon?: string;
    className?: string;
    loading?: "eager" | "lazy";
}

/**
 * Images that failed before hydration never reach React's `onError`, so load those again. An image
 * without a natural width may also be an SVG without a size, which then just loads from cache.
 */
function retryFailedImage(image: HTMLImageElement | null) {
    if (image?.complete && !image.naturalWidth) {
        // eslint-disable-next-line no-self-assign
        image.src = image.src;
    }
}

/**
 * Brand icon for the current theme, or the label's first letter when there is no icon.
 *
 * `ThemedComponent` renders both variants during SSR and hydration, so the icon never flashes the
 * wrong theme, then drops to the one in use. The theme is a `data-theme` attribute the reader
 * toggles, so `prefers-color-scheme` would follow the wrong signal.
 */
export const IntegrationsIcon: React.FC<IntegrationsIconProps> = ({
    slug,
    label,
    icon,
    className,
    loading = "lazy",
}) => {
    // Holds the slug, so that the next icon rendered in this place gets its own attempt.
    const [failedSlug, setFailedSlug] = useState<string | null>(null);
    const onError = useCallback(() => setFailedSlug(slug), [slug]);

    if (failedSlug === slug) {
        return (
            <span className={clsx(styles.icon, styles.monogram, className)} aria-hidden="true">
                {label.charAt(0)}
            </span>
        );
    }

    return (
        <span className={clsx(styles.icon, className)} aria-hidden="true">
            <ThemedComponent>
                {({ theme, className: themedClassName }) => (
                    <img
                        ref={retryFailedImage}
                        className={themedClassName}
                        src={
                            icon ? `${icon}/${theme}.svg` : `${ICON_BASE_URL}/${slug}/icon_${theme}`
                        }
                        alt=""
                        loading={loading}
                        decoding="async"
                        onError={onError}
                    />
                )}
            </ThemedComponent>
        </span>
    );
};

/**
 * Protocol labels, separated by a dot for the eye and a comma for a reader: on its own a `·`
 * is either skipped or read out as "middle dot", depending on punctuation verbosity.
 */
export const IntegrationsProtocols: React.FC<{ labels: readonly string[] }> = ({ labels }) => (
    <>
        {labels.map((label, index) => (
            <React.Fragment key={label}>
                {index ? (
                    <>
                        <span className={styles.visuallyHidden}>, </span>
                        <span aria-hidden="true"> · </span>
                    </>
                ) : null}
                {label}
            </React.Fragment>
        ))}
    </>
);

/** `view-transition-name` values must be unique, valid identifiers. */
function transitionName(scope: string, slug: string): string {
    return `ak-${scope}-${slug}`.replace(/[^a-z0-9-]/gi, "-");
}

export interface IntegrationsTileProps {
    integration: Integration;
    /** Section the tile is rendered in, to keep its transition name unique. */
    scope: string;
}

export const IntegrationsTile: React.FC<IntegrationsTileProps> = ({ integration, scope }) => (
    <li style={{ viewTransitionName: transitionName(scope, integration.slug) }}>
        <Link className={styles.tile} to={integration.href}>
            <IntegrationsIcon
                slug={integration.slug}
                label={integration.label}
                icon={integration.icon}
            />
            <div className={styles.tileBody}>
                <span className={styles.label}>{integration.label}</span>
                {integration.protocolLabels.length ? (
                    <span className={styles.protocols}>
                        <IntegrationsProtocols labels={integration.protocolLabels} />
                    </span>
                ) : null}
            </div>
        </Link>
    </li>
);
