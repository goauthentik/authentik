import {
    EMPTY_FILTERS,
    Filters,
    Integration,
    matches,
    useIntegrations,
    useSources,
} from "./data.ts";
import { IntegrationsContribute } from "./IntegrationsContribute/index.tsx";
import { IntegrationsEmptyState } from "./IntegrationsEmptyState/index.tsx";
import { IntegrationsFilterBar } from "./IntegrationsFilterBar/index.tsx";
import { IntegrationsHub } from "./IntegrationsHub/index.tsx";
import { IntegrationsTile } from "./IntegrationsTile/index.tsx";
import styles from "./styles.module.css";

import { useHistory, useLocation } from "@docusaurus/router";
import Heading from "@theme/Heading";
import React, { useCallback, useDeferredValue, useMemo } from "react";
import { flushSync } from "react-dom";

const PARAMS = { query: "q", category: "category" } as const;
const DEFAULT_NUMBER_FORMATTER = new Intl.NumberFormat();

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

/**
 * Keeps the filters in the query string, so a filtered view can be linked and survives Back.
 */
function useFilters(): [Filters, (next: Partial<Filters>) => void] {
    const location = useLocation();
    const history = useHistory();

    const filters = useMemo(() => {
        const params = new URLSearchParams(location.search);

        return {
            query: params.get(PARAMS.query) ?? "",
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
    <ul role="list" className={styles.grid}>
        {integrations.map((integration) => (
            <IntegrationsTile key={integration.href} integration={integration} scope={scope} />
        ))}
    </ul>
);

/**
 * `[folder, label]` pairs from `categories.mjs`, in display order.
 */
export type IntegrationItem = [folder: string, label: string];

/** Source guides from the Topics site, sorted in with the integration categories. */
const SOURCE_CATEGORIES: readonly IntegrationItem[] = [
    ["social-logins", "Social Logins"],
    ["directory-sync", "Directory Sync"],
];

export interface IntegrationsDirectoryProps {
    categories: readonly IntegrationItem[];
}

export const IntegrationsDirectory: React.FC<IntegrationsDirectoryProps> = ({
    categories: guideCategories,
}) => {
    const guides = useIntegrations();
    const sources = useSources();
    const integrations = useMemo(() => [...guides, ...sources], [guides, sources]);
    const categories = useMemo(
        () =>
            [...guideCategories, ...SOURCE_CATEGORIES].sort(([, a], [, b]) =>
                a.localeCompare(b, "en", { sensitivity: "base" }),
            ),
        [guideCategories],
    );
    const [filters, setFilters] = useFilters();

    const query = useDeferredValue(filters.query);
    const active = useMemo(() => ({ ...filters, query }), [filters, query]);
    const labels = useMemo(() => new Map(categories), [categories]);

    const visibleIntegrations = useMemo(
        () =>
            integrations.filter((integration) =>
                matches(integration, active, labels.get(integration.category) ?? ""),
            ),
        [integrations, active, labels],
    );

    const filtered = !!(active.query || active.category);

    const matching = useMemo(
        () =>
            filtered ? new Set(visibleIntegrations.map((integration) => integration.href)) : null,
        [filtered, visibleIntegrations],
    );

    const empty = filtered && !visibleIntegrations.length;

    const integrationCount = integrations.length;
    const leadMessage = `Step-by-step guides for connecting ${DEFAULT_NUMBER_FORMATTER.format(integrationCount)} integrations to authentik.`;

    return (
        <div className={styles.directory}>
            <header className={styles.hero}>
                <div className={styles.heroText}>
                    <Heading as="h1" className={styles.title}>
                        Integrations
                    </Heading>
                    <p className={styles.lead}>{leadMessage}</p>
                    <IntegrationsFilterBar
                        filters={filters}
                        onChange={setFilters}
                        categories={categories}
                        integrationCount={integrationCount}
                        matchingCount={filtered ? visibleIntegrations.length : null}
                    />
                </div>
                <IntegrationsHub
                    integrations={guides}
                    matching={matching}
                    filterKey={`${active.category}|${active.query}`}
                />
            </header>

            {categories.map(([category, label]) => {
                const inCategory = visibleIntegrations.filter(
                    (integration) => integration.category === category,
                );

                if (!inCategory.length) return null;

                return (
                    <section key={category} className={styles.section}>
                        <Heading
                            as="h2"
                            id={category}
                            className={styles.heading}
                            style={{ viewTransitionName: `ak-heading-${category}` }}
                        >
                            <span className={styles.headingPrimary}>{label}</span>
                            {/* Decorative: a reader hears the tally from the list below, and a
                                heading named "Monitoring 12" is worse to navigate by. */}
                            <span className={styles.count} aria-hidden="true">
                                {inCategory.length}
                            </span>
                        </Heading>
                        <Grid integrations={inCategory} scope={category} />
                    </section>
                );
            })}

            {empty ? (
                <IntegrationsEmptyState
                    query={active.query}
                    onClear={() => setFilters(EMPTY_FILTERS)}
                />
            ) : (
                <IntegrationsContribute />
            )}
        </div>
    );
};

export default IntegrationsDirectory;
