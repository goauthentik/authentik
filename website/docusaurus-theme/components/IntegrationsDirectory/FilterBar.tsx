import { EMPTY_FILTERS, Filters, Protocol } from "./data.ts";
import styles from "./styles.module.css";

import clsx from "clsx";
import React, { useId } from "react";

export interface FilterBarProps {
    filters: Filters;
    onChange: (next: Partial<Filters>) => void;
    categories: ReadonlyArray<readonly [string, string]>;
    /** Protocols offered as filters. */
    protocols: readonly Protocol[];
    /** Guides in the whole directory. */
    guideCount: number;
    /** Guides matching every filter, or `null` when nothing is filtered. */
    shownCount: number | null;
}

/** Search, protocol and category filters in one card. */
export const FilterBar: React.FC<FilterBarProps> = ({
    filters,
    onChange,
    categories,
    protocols,
    guideCount,
    shownCount,
}) => {
    const searchId = useId();
    const categoryId = useId();

    const chip = (id: string, label: string) => (
        <button
            key={id || "any"}
            type="button"
            className={clsx(styles.chip, filters.protocol === id && styles.chipActive)}
            aria-pressed={filters.protocol === id}
            onClick={() => onChange({ protocol: filters.protocol === id ? "" : id })}
        >
            {label}
        </button>
    );

    return (
        <div className={styles.command}>
            <div role="search" className={styles.commandSearch}>
                <label htmlFor={searchId} className={styles.visuallyHidden}>
                    Search integrations
                </label>
                <svg className={styles.searchIcon} viewBox="0 0 20 20" aria-hidden="true">
                    <path
                        d="M8.5 3a5.5 5.5 0 1 0 3.4 9.8l3.6 3.7 1.1-1.1-3.7-3.6A5.5 5.5 0 0 0 8.5 3Zm0 1.5a4 4 0 1 1 0 8 4 4 0 0 1 0-8Z"
                        fill="currentColor"
                    />
                </svg>
                <input
                    id={searchId}
                    className={styles.searchInput}
                    type="search"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={`Search ${guideCount} integrations`}
                    value={filters.query}
                    onChange={(event) => onChange({ query: event.target.value })}
                />
                <span className={styles.resultCount} aria-live="polite">
                    {shownCount === null ? null : (
                        <>
                            {shownCount} {shownCount === 1 ? "result" : "results"}
                            <button
                                type="button"
                                className={styles.clearButton}
                                onClick={() => onChange(EMPTY_FILTERS)}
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
                        </>
                    )}
                </span>
            </div>

            <div className={styles.commandCategory}>
                <label htmlFor={categoryId} className={styles.visuallyHidden}>
                    Category
                </label>
                <select
                    id={categoryId}
                    className={clsx(styles.select, filters.category && styles.selectActive)}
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
            </div>

            <div className={styles.chips} role="group" aria-label="Filter by protocol">
                {chip("", "Any protocol")}
                {protocols.map(({ id, label }) => chip(id, label))}
            </div>
        </div>
    );
};
