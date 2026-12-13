import { EMPTY_FILTERS, Filters, Protocol } from "./data.ts";
import styles from "./styles.module.css";

import clsx from "clsx";
import React, { useEffect, useId, useRef, useState } from "react";

/** Adds `data-stuck` once the bar pins under the navbar, so it can show its edge. */
function useStuck<T extends HTMLElement>() {
    const sentinel = useRef<T>(null);
    const [stuck, setStuck] = useState(false);

    useEffect(() => {
        const element = sentinel.current;

        if (!element) return;

        const observer = new IntersectionObserver(([entry]) => setStuck(!entry?.isIntersecting), {
            // Navbar height (60px) plus one, so the sentinel counts as gone once the bar pins.
            rootMargin: "-61px 0px 0px 0px",
        });

        observer.observe(element);

        return () => observer.disconnect();
    }, []);

    return [sentinel, stuck] as const;
}

export interface FilterBarProps {
    filters: Filters;
    onChange: (next: Partial<Filters>) => void;
    categories: ReadonlyArray<readonly [string, string]>;
    /** Protocols offered as filters. */
    protocols: readonly Protocol[];
    /** Guides per protocol ID, counted under the current search and category. */
    protocolCounts: ReadonlyMap<string, number>;
    /** Guides matching the search and category, before the protocol filter. */
    total: number;
    /** Guides in the whole directory. */
    guideCount: number;
    /** Guides matching every filter, or `null` when nothing is filtered. */
    shownCount: number | null;
}

export const FilterBar: React.FC<FilterBarProps> = ({
    filters,
    onChange,
    categories,
    protocols,
    protocolCounts,
    total,
    guideCount,
    shownCount,
}) => {
    const searchId = useId();
    const categoryId = useId();
    const [sentinel, stuck] = useStuck<HTMLDivElement>();

    const segment = (id: string, label: string, count: number) => (
        <button
            key={id || "any"}
            type="button"
            className={clsx(styles.segment, filters.protocol === id && styles.segmentActive)}
            aria-pressed={filters.protocol === id}
            onClick={() => onChange({ protocol: filters.protocol === id ? "" : id })}
        >
            {label}
            <span className={styles.segmentCount}>{count}</span>
        </button>
    );

    return (
        <>
            <div ref={sentinel} className={styles.sentinel} />
            <div className={styles.toolbar} data-stuck={stuck || undefined}>
                <div className={styles.toolbarRow}>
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

                    <div className={styles.segments} role="group" aria-label="Filter by protocol">
                        {segment("", "All", total)}
                        {protocols.map(({ id, label }) =>
                            segment(id, label, protocolCounts.get(id) ?? 0),
                        )}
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

                <p className={styles.status} aria-live="polite">
                    {shownCount === null ? null : (
                        <>
                            Showing {shownCount} of {guideCount}
                            <button
                                type="button"
                                className={styles.clear}
                                onClick={() => onChange(EMPTY_FILTERS)}
                            >
                                Clear filters
                            </button>
                        </>
                    )}
                </p>
            </div>
        </>
    );
};
