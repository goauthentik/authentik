import { Filters, PROTOCOLS } from "./data.ts";
import styles from "./styles.module.css";

import clsx from "clsx";
import React, { useId } from "react";

export interface FilterBarProps {
    filters: Filters;
    onChange: (next: Partial<Filters>) => void;
    categories: ReadonlyArray<readonly [string, string]>;
    /** Guides per protocol ID, counted under the current search and category. */
    protocolCounts: ReadonlyMap<string, number>;
    /** Guides matching the search and category, before the protocol filter. */
    total: number;
    /** Guides in the whole directory. */
    guideCount: number;
}

export const FilterBar: React.FC<FilterBarProps> = ({
    filters,
    onChange,
    categories,
    protocolCounts,
    total,
    guideCount,
}) => {
    const searchId = useId();
    const categoryId = useId();
    const protocols = PROTOCOLS.filter(
        ({ id }) => protocolCounts.get(id) || filters.protocol === id,
    );

    return (
        <div className={styles.filters}>
            <div className={styles.filterRow}>
                <div role="search" className={styles.search}>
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
                </div>

                <label htmlFor={categoryId} className={styles.visuallyHidden}>
                    Category
                </label>
                <select
                    id={categoryId}
                    className={styles.select}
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

            <div className={styles.protocols} role="group" aria-label="Filter by protocol">
                <button
                    type="button"
                    className={clsx(styles.pill, !filters.protocol && styles.pillActive)}
                    aria-pressed={!filters.protocol}
                    onClick={() => onChange({ protocol: "" })}
                >
                    Any protocol <span className={styles.pillCount}>{total}</span>
                </button>
                {protocols.map(({ id, label }) => (
                    <button
                        key={id}
                        type="button"
                        className={clsx(styles.pill, filters.protocol === id && styles.pillActive)}
                        aria-pressed={filters.protocol === id}
                        onClick={() => onChange({ protocol: filters.protocol === id ? "" : id })}
                    >
                        {label}{" "}
                        <span className={styles.pillCount}>{protocolCounts.get(id) ?? 0}</span>
                    </button>
                ))}
            </div>
        </div>
    );
};
