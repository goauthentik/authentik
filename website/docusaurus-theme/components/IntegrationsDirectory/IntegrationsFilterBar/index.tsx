import styles from "./styles.module.css";

import { EMPTY_FILTERS, Filters } from "#components/IntegrationsDirectory/data.ts";
import type { IntegrationItem } from "#components/IntegrationsDirectory/index.tsx";

import clsx from "clsx";
import React, { memo, useId, useMemo, useRef } from "react";

/** One formatter, so the placeholder and the tally group digits the same way. */
const NUMBER_FORMAT = new Intl.NumberFormat();

export interface IntegrationsFilterBarProps {
    filters: Filters;
    onChange: (next: Partial<Filters>) => void;
    categories: readonly IntegrationItem[];
    /**
     * Integrations in the whole directory.
     */
    integrationCount: number;
    /**
     * Integrations matching every filter, or `null` when nothing is filtered.
     *
     * Tracks the deferred filter value, not the one the field shows, so the tally does not
     * run ahead of the list it describes.
     */
    matchingCount: number | null;
}

/**
 * A search field with the category picker built in.
 */
export const IntegrationsFilterBar: React.FC<IntegrationsFilterBarProps> = ({
    filters,
    onChange,
    categories,
    integrationCount,
    matchingCount,
}) => {
    const searchInputRef = useRef<HTMLInputElement>(null);
    const searchID = useId();
    const categoryID = useId();

    const placeholder = useMemo(() => {
        const formatted = NUMBER_FORMAT.format(integrationCount);
        const noun = integrationCount === 1 ? "integration" : "integrations";

        return `Search ${formatted} ${noun}...`;
    }, [integrationCount]);

    const matchText =
        matchingCount === null
            ? ""
            : `${NUMBER_FORMAT.format(matchingCount)} ${
                  matchingCount === 1 ? "integration" : "integrations"
              }`;

    const clearFilters = () => {
        onChange(EMPTY_FILTERS);
        searchInputRef.current?.focus();
    };

    return (
        <div className={styles.filters}>
            {/* `role` is redundant in browsers that map <search>, but this site still targets
                Chrome 109 and iOS 16, which predate it. */}
            <search role="search" className={styles.searchBox}>
                <label htmlFor={searchID} className={styles.visuallyHidden}>
                    Search integrations
                </label>
                <svg className={styles.searchIcon} viewBox="0 0 20 20" aria-hidden="true">
                    <path
                        d="M8.5 3a5.5 5.5 0 1 0 3.4 9.8l3.6 3.7 1.1-1.1-3.7-3.6A5.5 5.5 0 0 0 8.5 3Zm0 1.5a4 4 0 1 1 0 8 4 4 0 0 1 0-8Z"
                        fill="currentColor"
                    />
                </svg>
                <input
                    ref={searchInputRef}
                    id={searchID}
                    className={styles.searchInput}
                    type="search"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={placeholder}
                    value={filters.query}
                    onChange={(event) => onChange({ query: event.target.value })}
                />
                <div className={styles.resultCount}>
                    {/* Mounted even while empty: a reader announces what a live region changes to,
                not the text it arrives carrying. Atomic, so the whole "12 results" is read
                rather than the changed number alone. The button stays outside it, or it is
                read out every time it appears. */}
                    <span className={styles.resultCountText} aria-live="polite" aria-atomic="true">
                        {matchText}
                    </span>
                    <ClearFiltersButton count={matchingCount} onClick={clearFilters} />
                </div>

                <label htmlFor={categoryID} className={styles.visuallyHidden}>
                    Category
                </label>
                <select
                    id={categoryId}
                    className={clsx(
                        "text--semibold text--truncate",
                        styles.select,
                        filters.category && styles.selectActive,
                    )}
                    value={filters.category}
                    onChange={(event) => onChange({ category: event.target.value })}
                >
                    <option value="">All categories</option>
                    {categories.map(([id, label]) => (
                        <option key={id} value={id}>
                            {label}
                        </option>
                    ))}
                </select>

interface ClearFiltersButtonProps {
    /** Integrations matching every filter, or `null` when nothing is filtered. */
    count: number | null;
    onClick: () => void;
}

const ClearFiltersButton = memo<ClearFiltersButtonProps>(({ count, onClick }) => {
    if (count === null) return null;

    return (
        <button
            type="button"
            className={styles.clearButton}
            onClick={onClick}
            aria-label="Clear filters"
            title="Clear filters"
        >
            <svg viewBox="0 0 16 16" aria-hidden="true">
                <path
                    d="m4.5 3.4 3.5 3.5 3.5-3.5 1.1 1.1L9.1 8l3.5 3.5-1.1 1.1L8 9.1l-3.5 3.5-1.1-1.1L6.9 8 3.4 4.5l1.1-1.1Z"
                    fill="currentColor"
                />
            </svg>
        </button>
    );
});

ClearFiltersButton.displayName = "ClearFiltersButton";
            </search>
        </div>
    );
};
