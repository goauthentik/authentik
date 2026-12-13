import {
    EMPTY_FILTERS,
    Filters,
    Integration,
    matches,
    PROTOCOLS,
    useIntegrations,
} from "./data.ts";
import { FilterBar } from "./FilterBar.tsx";
import { HeroMosaic } from "./HeroMosaic.tsx";
import { IntegrationTile } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import Link from "@docusaurus/Link";
import { useHistory, useLocation } from "@docusaurus/router";
import Heading from "@theme/Heading";
import React, { useCallback, useDeferredValue, useMemo } from "react";

const PARAMS = { query: "q", protocol: "protocol", category: "category" } as const;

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

            history.replace({ ...location, search: search ? `?${search}` : "" });
        },
        [filters, history, location],
    );

    return [filters, update];
}

const Grid: React.FC<{ integrations: readonly Integration[] }> = ({ integrations }) => (
    <ul className={styles.grid}>
        {integrations.map((integration) => (
            <IntegrationTile key={integration.href} integration={integration} />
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
    const deferred = useDeferredValue(filters);
    const labels = useMemo(() => new Map(categories), [categories]);

    // Everything matching the search and category, before the protocol filter,
    // so each protocol pill can show how many results it would leave.
    const unscoped = useMemo(
        () =>
            integrations.filter((integration) =>
                matches(
                    integration,
                    { ...deferred, protocol: "" },
                    labels.get(integration.category) ?? "",
                ),
            ),
        [integrations, deferred, labels],
    );

    const protocolCounts = useMemo(() => {
        const counts = new Map<string, number>();

        for (const integration of unscoped) {
            for (const id of integration.protocols) counts.set(id, (counts.get(id) ?? 0) + 1);
        }

        return counts;
    }, [unscoped]);

    const shown = deferred.protocol
        ? unscoped.filter((integration) => integration.protocols.includes(deferred.protocol))
        : unscoped;

    const filtered = Boolean(deferred.query || deferred.protocol || deferred.category);
    const tested = filtered ? [] : integrations.filter((integration) => integration.tested);
    const protocol = PROTOCOLS.find(({ id }) => id === deferred.protocol);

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
                    <FilterBar
                        filters={filters}
                        onChange={setFilters}
                        categories={categories}
                        protocolCounts={protocolCounts}
                        total={unscoped.length}
                        guideCount={integrations.length}
                    />
                </div>
                <HeroMosaic />
            </header>

            <div className={styles.results} aria-live="polite">
                {filtered ? (
                    <p className={styles.status}>
                        {shown.length} of {integrations.length} integrations
                        <button
                            type="button"
                            className={styles.clear}
                            onClick={() => setFilters(EMPTY_FILTERS)}
                        >
                            Clear filters
                        </button>
                    </p>
                ) : null}
            </div>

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
                    <Grid integrations={tested} />
                </section>
            ) : null}

            {categories.map(([category, label]) => {
                const inCategory = shown.filter((integration) => integration.category === category);

                if (!inCategory.length) return null;

                return (
                    <section key={category} className={styles.section}>
                        <Heading as="h2" id={category} className={styles.heading}>
                            {label}
                            <span className={styles.count}>{inCategory.length}</span>
                        </Heading>
                        <Grid integrations={inCategory} />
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
                </div>
            ) : null}
        </div>
    );
};

export default IntegrationsDirectory;
