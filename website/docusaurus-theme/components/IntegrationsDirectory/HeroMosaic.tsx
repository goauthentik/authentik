import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import React from "react";

const COLUMNS = 7;
const ROWS = 5;
const CENTER = { row: 2, column: 3 };

/** Recognizable guides arranged around authentik, read left to right, top to bottom. */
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
    "outline",
    "zammad",
    "discourse",
];

/**
 * Decorative grid of guide icons with authentik in the middle.
 *
 * Icons fade in once, outward from the center. Hidden from assistive technology,
 * since every icon also appears, labeled, in the directory below.
 */
export const HeroMosaic: React.FC = () => {
    const cells: React.ReactNode[] = [];
    let next = 0;

    for (let row = 0; row < ROWS; row++) {
        for (let column = 0; column < COLUMNS; column++) {
            const distance = Math.hypot(row - CENTER.row, column - CENTER.column);
            const style = { "--distance": distance.toFixed(2) } as React.CSSProperties;

            if (row === CENTER.row && column === CENTER.column) {
                cells.push(
                    <span key="authentik" className={styles.mosaicCenter} style={style}>
                        <img
                            src="https://goauthentik.io/img/icon.png"
                            alt=""
                            width={36}
                            height={36}
                        />
                    </span>,
                );
                continue;
            }

            const slug = SLUGS[next++] ?? "";

            cells.push(
                <IntegrationIcon
                    key={slug}
                    slug={slug}
                    label={slug}
                    className={styles.mosaicCell}
                    style={style}
                />,
            );
        }
    }

    return (
        <div className={styles.mosaic} aria-hidden="true">
            {cells}
        </div>
    );
};
