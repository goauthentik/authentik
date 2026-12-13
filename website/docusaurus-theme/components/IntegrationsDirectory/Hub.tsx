import { Integration, PROTOCOL_LABELS } from "./data.ts";
import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React, { useState } from "react";

const COLUMNS = 7;
const ROWS = 5;
const CENTER = { row: 2, column: 3 };
const CELL = 48;
const GAP = 16;
const PITCH = CELL + GAP;
const WIDTH = COLUMNS * CELL + (COLUMNS - 1) * GAP;
const HEIGHT = ROWS * CELL + (ROWS - 1) * GAP;

/** Space kept clear around the icons at either end of a spoke. */
const INSET = { center: 34, icon: 22 };

/** Recognizable guides arranged around authentik, left to right, top to bottom. */
const SLUGS = [
    "grafana",
    "gitlab",
    "slack",
    "proxmox-ve",
    "argocd",
    "notion",
    "jenkins",
    "nextcloud",
    "1password",
    "aws",
    "home-assistant",
    "immich",
    "sentry",
    "minio",
    "vaultwarden",
    "mattermost",
    "google",
    "hashicorp-vault",
    "wazuh",
    "ghec",
    "rancher",
    "jellyfin",
    "apple",
    "stripe",
    "n8n",
    "netbox",
    "tailscale",
    "paperless-ngx",
    "harbor",
    "gitea",
    "open-webui",
    "bookstack",
    "zammad",
    "discourse",
];

interface Spoke {
    integration: Integration;
    row: number;
    column: number;
    distance: number;
    /** Spoke endpoints in SVG user units, trimmed clear of both icons. */
    line: { x1: number; y1: number; x2: number; y2: number };
}

function layout(bySlug: ReadonlyMap<string, Integration>): Spoke[] {
    const cx = CENTER.column * PITCH + CELL / 2;
    const cy = CENTER.row * PITCH + CELL / 2;
    const spokes: Spoke[] = [];
    let next = 0;

    for (let row = 0; row < ROWS; row++) {
        for (let column = 0; column < COLUMNS; column++) {
            if (row === CENTER.row && column === CENTER.column) continue;

            const integration = bySlug.get(SLUGS[next++] ?? "");

            if (!integration) continue;

            const x = column * PITCH + CELL / 2;
            const y = row * PITCH + CELL / 2;
            const length = Math.hypot(x - cx, y - cy);
            const ux = (x - cx) / length;
            const uy = (y - cy) / length;

            spokes.push({
                integration,
                row,
                column,
                distance: Math.hypot(row - CENTER.row, column - CENTER.column),
                line: {
                    x1: cx + ux * INSET.center,
                    y1: cy + uy * INSET.center,
                    x2: x - ux * INSET.icon,
                    y2: y - uy * INSET.icon,
                },
            });
        }
    }

    return spokes;
}

export interface HubProps {
    integrations: readonly Integration[];
    /** Hrefs of guides matching the current filters, or `null` when nothing is filtered. */
    matching: ReadonlySet<string> | null;
    /** Changes whenever the filters do, to replay the spoke animation. */
    filterKey: string;
}

/**
 * authentik at the center of a grid of guide icons, joined by spokes.
 *
 * Spokes to guides that match the current filters light up, so picking a protocol
 * shows at a glance which of these services support it. Decorative: every icon also
 * appears, labeled and reachable by keyboard, in the directory below.
 */
export const Hub: React.FC<HubProps> = ({ integrations, matching, filterKey }) => {
    // Pointer events, not mouse events: Docusaurus' Link replaces onMouseEnter with its prefetch handler.
    const [hovered, setHovered] = useState<Integration | null>(null);
    const bySlug = new Map(integrations.map((integration) => [integration.slug, integration]));
    const spokes = layout(bySlug);
    const isLit = (integration: Integration) => matching?.has(integration.href) ?? false;

    return (
        <div className={styles.hub} aria-hidden="true">
            <div className={styles.hubStage} style={{ width: WIDTH, height: HEIGHT }}>
                <svg
                    className={styles.spokes}
                    viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                    width={WIDTH}
                    height={HEIGHT}
                >
                    {spokes.map(({ integration, line }) => (
                        <line key={integration.slug} className={styles.spoke} {...line} />
                    ))}
                    <g key={filterKey}>
                        {spokes
                            .filter(
                                ({ integration }) =>
                                    isLit(integration) || hovered?.slug === integration.slug,
                            )
                            .map(({ integration, line, distance }) => (
                                <line
                                    key={integration.slug}
                                    className={styles.spokeLit}
                                    pathLength={1}
                                    style={{ "--distance": distance } as React.CSSProperties}
                                    {...line}
                                />
                            ))}
                    </g>
                </svg>

                <img
                    className={styles.hubCenter}
                    src="https://goauthentik.io/img/icon.svg"
                    alt=""
                    width={56}
                    height={56}
                    style={{
                        left: CENTER.column * PITCH + CELL / 2,
                        top: CENTER.row * PITCH + CELL / 2,
                    }}
                />

                {spokes.map(({ integration, row, column, distance }) => (
                    <Link
                        key={integration.slug}
                        to={integration.href}
                        tabIndex={-1}
                        className={clsx(
                            styles.hubNode,
                            matching && !isLit(integration) && styles.hubNodeDim,
                        )}
                        style={
                            {
                                "left": column * PITCH,
                                "top": row * PITCH,
                                "--distance": distance.toFixed(2),
                            } as React.CSSProperties
                        }
                        onPointerEnter={() => setHovered(integration)}
                        onPointerLeave={() => setHovered(null)}
                    >
                        <IntegrationIcon slug={integration.slug} label={integration.label} />
                    </Link>
                ))}
            </div>

            <p className={styles.hubCaption}>
                {hovered ? (
                    <>
                        <span className={styles.hubCaptionName}>{hovered.label}</span>
                        {hovered.protocols.map((id) => (
                            <span key={id} className={styles.tag}>
                                {PROTOCOL_LABELS.get(id) ?? id}
                            </span>
                        ))}
                    </>
                ) : null}
            </p>
        </div>
    );
};
