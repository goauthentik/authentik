import { Integration } from "../data.ts";
import { IntegrationsIcon } from "../IntegrationsTile/index.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import clsx from "clsx";
import React, { useState } from "react";

/**
 * Icons on the hub, inner ring first: names most readers recognize, mixed with the most
 * visited self-hosted guides. Slugs without a guide are skipped.
 */
const HUB = [
    // Inner ring
    "nextcloud",
    "aws",
    "google",
    "microsoft-saml",
    "ghec",
    "cloudflare",
    "jellyfin",
    "home-assistant",
    // Outer ring
    "anthropic",
    "linear",
    "fleet",
    "slack",
    "gitlab",
    "grafana",
    "1password",
    "proxmox-ve",
    "immich",
    "tailscale",
    "atlassian",
    "salesforce",
    "notion",
    "vaultwarden",
    "argocd",
    "zoom",
];

/** Rings from the center out. */
const RINGS = [
    { radius: 100, count: 8, seconds: 150 },
    { radius: 180, count: 16, seconds: 240 },
] as const;

const NODE = 44;
const SIZE = 2 * (RINGS[RINGS.length - 1]!.radius + NODE / 2) + 8;
const CENTER = SIZE / 2;

/** Space kept clear around the center disc and the icons at either end of a spoke. */
const INSET = { center: 46, node: 22 };

interface Node {
    integration: Integration;
    x: number;
    y: number;
    line: { x1: number; y1: number; x2: number; y2: number };
}

function layout(integrations: readonly Integration[]): Node[][] {
    const bySlug = new Map(integrations.map((integration) => [integration.slug, integration]));
    const queue = HUB.map((slug) => bySlug.get(slug)).filter(
        (integration): integration is Integration => Boolean(integration),
    );

    return RINGS.map(({ radius, count }, ring) => {
        // Offset alternate rings by half a step so spokes don't line up.
        const offset = -Math.PI / 2 + (ring % 2 ? Math.PI / count : 0);

        return queue.splice(0, count).map((integration, index) => {
            const angle = offset + (index / count) * 2 * Math.PI;
            const ux = Math.cos(angle);
            const uy = Math.sin(angle);

            return {
                integration,
                x: CENTER + ux * radius,
                y: CENTER + uy * radius,
                line: {
                    x1: CENTER + ux * INSET.center,
                    y1: CENTER + uy * INSET.center,
                    x2: CENTER + ux * (radius - INSET.node),
                    y2: CENTER + uy * (radius - INSET.node),
                },
            };
        });
    });
}

export interface IntegrationsHubProps {
    integrations: readonly Integration[];
    /** Hrefs of guides matching the current filters, or `null` when nothing is filtered. */
    matching: ReadonlySet<string> | null;
    /** Changes whenever the filters do, to replay the spoke animation. */
    filterKey: string;
}

/**
 * authentik at the center of slowly turning rings of guide icons, joined by spokes.
 *
 * When a filter matches guides on the hub, those spokes light up and the rest dim.
 * When a filter matches only guides outside the hub, the rings stay full brightness
 * instead of fading out as if nothing matched; true zero-result filters still dim.
 * The rings pause while hovered and stay still under reduced motion. Decorative:
 * every icon also appears, labeled and reachable by keyboard, in the directory below.
 */
export const IntegrationsHub: React.FC<IntegrationsHubProps> = ({
    integrations,
    matching,
    filterKey,
}) => {
    // Pointer events, not mouse events: Docusaurus' Link replaces onMouseEnter with its prefetch handler.
    const [hovered, setHovered] = useState<Integration | null>(null);
    const rings = layout(integrations);
    const anyHubMatch =
        matching !== null &&
        rings.some((nodes) => nodes.some(({ integration }) => matching.has(integration.href)));
    const dimUnmatched = matching !== null && (matching.size === 0 || anyHubMatch);
    const isLit = (integration: Integration) =>
        matching?.has(integration.href) || hovered?.slug === integration.slug;

    return (
        <div className={styles.hub} aria-hidden="true">
            <div className={styles.hubStage} style={{ width: SIZE, height: SIZE }}>
                <svg className={styles.orbits} viewBox={`0 0 ${SIZE} ${SIZE}`}>
                    {RINGS.map(({ radius }) => (
                        <circle key={radius} cx={CENTER} cy={CENTER} r={radius} />
                    ))}
                </svg>

                {rings.map((nodes, ring) => (
                    <div
                        key={ring}
                        className={styles.ring}
                        style={
                            {
                                "--spin": `${RINGS[ring]!.seconds}s`,
                                "--direction": ring % 2 ? "reverse" : "normal",
                                "--counter": ring % 2 ? "normal" : "reverse",
                            } as React.CSSProperties
                        }
                    >
                        <svg className={styles.spokes} viewBox={`0 0 ${SIZE} ${SIZE}`}>
                            {/* Resting spokes reach the inner ring only; the rest appear when lit. */}
                            {ring === 0
                                ? nodes.map(({ integration, line }) => (
                                      <line
                                          key={integration.slug}
                                          className={styles.spoke}
                                          {...line}
                                      />
                                  ))
                                : null}
                            <g key={filterKey}>
                                {nodes
                                    .filter(({ integration }) => isLit(integration))
                                    .map(({ integration, line }) => (
                                        <line
                                            key={integration.slug}
                                            className={styles.spokeLit}
                                            pathLength={1}
                                            style={{ "--ring": ring } as React.CSSProperties}
                                            {...line}
                                        />
                                    ))}
                            </g>
                        </svg>

                        {nodes.map(({ integration, x, y }) => (
                            <Link
                                key={integration.slug}
                                to={integration.href}
                                tabIndex={-1}
                                className={clsx(
                                    styles.hubNode,
                                    dimUnmatched &&
                                        !matching.has(integration.href) &&
                                        styles.hubNodeDim,
                                )}
                                style={
                                    { "left": x, "top": y, "--ring": ring } as React.CSSProperties
                                }
                                onPointerEnter={() => setHovered(integration)}
                                onPointerLeave={() => setHovered(null)}
                            >
                                <span className={styles.hubNodeUpright}>
                                    <IntegrationsIcon
                                        slug={integration.slug}
                                        label={integration.label}
                                        className={styles.hubNodeIcon}
                                    />
                                </span>
                            </Link>
                        ))}
                    </div>
                ))}

                <span className={styles.hubCenter}>
                    <img src="https://goauthentik.io/img/icon.svg" alt="" width={44} height={44} />
                </span>
            </div>

            <p className={clsx("margin--none text--semibold", styles.hubCaption)}>
                {hovered?.label}
            </p>
        </div>
    );
};
