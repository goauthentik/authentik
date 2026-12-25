import { EMPTY_FILTERS, Filters } from "../data.ts";
import styles from "./styles.module.css";

import clsx from "clsx";
import React, { useId } from "react";

export interface IntegrationsFilterBarProps {
    filters: Filters;
    onChange: (next: Partial<Filters>) => void;
    categories: ReadonlyArray<readonly [string, string]>;
    /** Guides in the whole directory. */
    guideCount: number;
    /** Guides matching every filter, or `null` when nothing is filtered. */
    shownCount: number | null;
}

/**
 * A search field with the category picker built in.
 */
export const IntegrationsFilterBar: React.FC<IntegrationsFilterBarProps> = ({
    filters,
    onChange,
    categories,
    guideCount,
    shownCount,
}) => {
    const searchId = useId();
    const categoryId = useId();

    return (
        <div className={styles.filters}>
            {/* `role` is redundant in browsers that map <search>, but this site still targets
                Chrome 109 and iOS 16, which predate it. */}
            <search role="search" className={styles.searchBox}>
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
                <span className={styles.resultCount}>
                    {/* The region stays mounted so a later count is announced, and atomic so the
                        reader hears "12 results" rather than the changed number alone. The button
                        is kept out of it: a control moving in and out of a live region is read
                        aloud each time. */}
                    <span className={styles.resultCountText} aria-live="polite" aria-atomic="true">
                        {shownCount === null
                            ? ""
                            : `${shownCount} ${shownCount === 1 ? "result" : "results"}`}
                    </span>
                    {shownCount === null ? null : (
                        <button
                            type="button"
                            className={clsx("clean-btn", styles.clearButton)}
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
                    )}
                </span>

                <label htmlFor={categoryId} className={styles.visuallyHidden}>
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
            </search>
        </div>
    );
};
