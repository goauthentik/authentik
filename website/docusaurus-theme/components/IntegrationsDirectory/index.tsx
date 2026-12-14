import { Contribute } from "./Contribute.tsx";
import {
    EMPTY_FILTERS,
    Filters,
    Integration,
    matches,
    useIntegrations,
    useProtocols,
} from "./data.ts";
import { EmptyState } from "./EmptyState.tsx";
import { FilterBar } from "./FilterBar.tsx";
import { Hub } from "./Hub.tsx";
import { IntegrationTile } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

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

    const protocols = useProtocols();
    const filterProtocols = useMemo(
        () =>
            protocols.filter(
                ({ id, count }) => count >= MIN_FILTER_GUIDES || active.protocol === id,
            ),
        [protocols, active.protocol],
    );

    const shown = useMemo(
        () =>
            integrations.filter((integration) =>
                matches(integration, active, labels.get(integration.category) ?? ""),
            ),
        [integrations, active, labels],
    );

    const filtered = Boolean(active.query || active.protocol || active.category);
    const matching = useMemo(
        () => (filtered ? new Set(shown.map((integration) => integration.href)) : null),
        [filtered, shown],
    );

    const empty = filtered && !shown.length;

    return (
        <div className={styles.directory}>
            <header className={styles.hero}>
                <div className={styles.heroText}>
                    <Heading as="h1" className={styles.title}>
                        Integrations
                    </Heading>
                    <p className={styles.lead}>
                        Step-by-step guides for connecting {integrations.length} apps to authentik.
                    </p>
                    <FilterBar
                        filters={filters}
                        onChange={setFilters}
                        categories={categories}
                        protocols={filterProtocols}
                        guideCount={integrations.length}
                        shownCount={filtered ? shown.length : null}
                    />
                </div>
                <Hub
                    integrations={integrations}
                    matching={matching}
                    filterKey={`${active.protocol}|${active.category}|${active.query}`}
                />
            </header>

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

            {empty ? (
                <EmptyState query={active.query} onClear={() => setFilters(EMPTY_FILTERS)} />
            ) : (
                <Contribute />
            )}
        </div>
    );
};

export default IntegrationsDirectory;
