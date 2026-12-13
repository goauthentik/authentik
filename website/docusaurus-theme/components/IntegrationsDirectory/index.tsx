import { CategoryCards } from "./CategoryCards.tsx";
import {
    EMPTY_FILTERS,
    Filters,
    Integration,
    matches,
    PROTOCOLS,
    useIntegrations,
} from "./data.ts";
import { FilterBar } from "./FilterBar.tsx";
import { Hub } from "./Hub.tsx";
import { IntegrationTile } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import { useHistory, useLocation } from "@docusaurus/router";
import Heading from "@theme/Heading";
import React, { useCallback, useDeferredValue, useMemo } from "react";
import { flushSync } from "react-dom";

const PARAMS = { query: "q", protocol: "protocol", category: "category" } as const;

/** Protocols with fewer guides than this are tagged on tiles but not offered as filters. */
const MIN_FILTER_GUIDES = 3;

/**
 * Runs a DOM update inside a view transition, so tiles glide to their new places.
 * Skipped where unsupported and when the reader prefers reduced motion.
 */
function withTransition(update: () => void): void {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (!document.startViewTransition || reduceMotion) {
        update();
        return;
    }

    document.startViewTransition(() => flushSync(update));
}

/** Keeps the filters in the query string, so a filtered view can be linked and survives Back. */
function useFilters(): [Filters, (next: Partial<Filters>) => void] {
    const location = useLocation();
    const history = useHistory();

    const filters = useMemo(() => {
        const params = new URLSearchParams(location.search);

        return {
            query: params.get(PARAMS.query) ?? "",
            protocol: params.get(PARAMS.protocol) ?? "",
            category: params.get(PARAMS.category) ?? "",
        };
    }, [location.search]);

    const update = useCallback(
        (next: Partial<Filters>) => {
            const params = new URLSearchParams(location.search);

            for (const [key, value] of Object.entries({ ...filters, ...next })) {
                const name = PARAMS[key as keyof Filters];

                if (value) params.set(name, value);
                else params.delete(name);
            }

            const search = params.toString();
            const navigate = () =>
                history.replace({ ...location, search: search ? `?${search}` : "" });

            // Typing updates on every keystroke; only animate discrete choices.
            if (Object.keys(next).length === 1 && "query" in next) navigate();
            else withTransition(navigate);
        },
        [filters, history, location],
    );

    return [filters, update];
}

const Grid: React.FC<{ integrations: readonly Integration[]; scope: string }> = ({
    integrations,
    scope,
}) => (
    <ul className={styles.grid}>
        {integrations.map((integration) => (
            <IntegrationTile key={integration.href} integration={integration} scope={scope} />
        ))}
    </ul>
);

export interface IntegrationsDirectoryProps {
    /** `[folder, label]` pairs from `categories.mjs`, in display order. */
    categories: ReadonlyArray<readonly [string, string]>;
}

export const IntegrationsDirectory: React.FC<IntegrationsDirectoryProps> = ({ categories }) => {
    const integrations = useIntegrations();
    const [filters, setFilters] = useFilters();
    const query = useDeferredValue(filters.query);
    const active = useMemo(() => ({ ...filters, query }), [filters, query]);
    const labels = useMemo(() => new Map(categories), [categories]);

    const filterProtocols = useMemo(
        () =>
            PROTOCOLS.filter(
                ({ id }) =>
                    integrations.filter((integration) => integration.protocols.includes(id))
                        .length >= MIN_FILTER_GUIDES || active.protocol === id,
            ),
        [integrations, active.protocol],
    );

    // Everything matching the search and category, before the protocol filter,
    // so each protocol segment can show how many results it would leave.
    const unscoped = useMemo(
        () =>
            integrations.filter((integration) =>
                matches(
                    integration,
                    { ...active, protocol: "" },
                    labels.get(integration.category) ?? "",
                ),
            ),
        [integrations, active, labels],
    );

    const protocolCounts = useMemo(() => {
        const counts = new Map<string, number>();

        for (const integration of unscoped) {
            for (const id of integration.protocols) counts.set(id, (counts.get(id) ?? 0) + 1);
        }

        return counts;
    }, [unscoped]);

    const shown = active.protocol
        ? unscoped.filter((integration) => integration.protocols.includes(active.protocol))
        : unscoped;

    const filtered = Boolean(active.query || active.protocol || active.category);
    const matching = useMemo(
        () => (filtered ? new Set(shown.map((integration) => integration.href)) : null),
        [filtered, shown],
    );
    const tested = filtered ? [] : integrations.filter((integration) => integration.tested);
    const protocol = PROTOCOLS.find(({ id }) => id === active.protocol);

    const selectCategory = (category: string) => {
        setFilters({ category });
        document.getElementById("integrations-results")?.scrollIntoView({ block: "start" });
    };

    return (
        <div className={styles.directory}>
            <header className={styles.hero}>
                <div className={styles.heroText}>
                    <Heading as="h1" className={styles.title}>
                        Integrations
                    </Heading>
                    <p className={styles.lead}>
                        Step-by-step guides for signing in to {integrations.length} applications and
                        services with authentik. Each guide covers the provider to create in
                        authentik and the settings to change in the service.
                    </p>
                </div>
                <Hub
                    integrations={integrations}
                    matching={matching}
                    filterKey={`${active.protocol}|${active.category}|${active.query}`}
                />
            </header>

            <FilterBar
                filters={filters}
                onChange={setFilters}
                categories={categories}
                protocols={filterProtocols}
                protocolCounts={protocolCounts}
                total={unscoped.length}
                guideCount={integrations.length}
                shownCount={filtered ? shown.length : null}
            />

            <div id="integrations-results" className={styles.resultsAnchor} />

            {filtered ? null : (
                <section className={styles.section}>
                    <Heading as="h2" id="browse-by-category" className={styles.heading}>
                        Browse by category
                    </Heading>
                    <CategoryCards
                        categories={categories}
                        integrations={integrations}
                        onSelect={selectCategory}
                    />
                </section>
            )}

            {tested.length ? (
                <section className={styles.section}>
                    <Heading as="h2" id="tested-by-authentik" className={styles.heading}>
                        Tested by authentik
                        <span className={styles.count}>{tested.length}</span>
                    </Heading>
                    <p className={styles.sectionNote}>
                        The authentik team tests these guides against each release. All other guides
                        are maintained by the community.
                    </p>
                    <Grid integrations={tested} scope="tested" />
                </section>
            ) : null}

            {categories.map(([category, label]) => {
                const inCategory = shown.filter((integration) => integration.category === category);

                if (!inCategory.length) return null;

                return (
                    <section key={category} className={styles.section}>
                        <Heading
                            as="h2"
                            id={category}
                            className={styles.heading}
                            style={{ viewTransitionName: `ak-heading-${category}` }}
                        >
                            {label}
                            <span className={styles.count}>{inCategory.length}</span>
                        </Heading>
                        <Grid integrations={inCategory} scope={category} />
                    </section>
                );
            })}

            {filtered && !shown.length ? (
                <div className={styles.empty}>
                    <p className={styles.emptyTitle}>No guide matches these filters.</p>
                    <p>
                        A missing guide rarely means a missing integration.{" "}
                        {protocol ? (
                            <>
                                Any service that supports {protocol.label} can use the{" "}
                                <Link to={protocol.docs}>{protocol.label} provider</Link>.
                            </>
                        ) : (
                            <>
                                See <a href="#not-listed">Not listed?</a> to connect it with a
                                standard provider.
                            </>
                        )}
                    </p>
                    <button
                        type="button"
                        className={styles.clear}
                        onClick={() => setFilters(EMPTY_FILTERS)}
                    >
                        Clear filters
                    </button>
                </div>
            ) : null}
        </div>
    );
};

export default IntegrationsDirectory;
