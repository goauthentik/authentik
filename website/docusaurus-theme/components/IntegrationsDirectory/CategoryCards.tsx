import { Integration } from "./data.ts";
import { IntegrationIcon } from "./IntegrationTile.tsx";
import styles from "./styles.module.css";

import React from "react";

/** Icons previewed on each card. */
const PREVIEW = 4;

export interface CategoryCardsProps {
    categories: ReadonlyArray<readonly [string, string]>;
    integrations: readonly Integration[];
    onSelect: (category: string) => void;
}

/** One card per category, previewing a few of its guides. Selecting one filters to it. */
export const CategoryCards: React.FC<CategoryCardsProps> = ({
    categories,
    integrations,
    onSelect,
}) => (
    <ul className={styles.categories}>
        {categories.map(([id, label]) => {
            const guides = integrations.filter((integration) => integration.category === id);

            if (!guides.length) return null;

            // Tested guides first: they tend to be the best-known names in a category.
            const preview = [...guides]
                .sort((a, b) => Number(b.tested) - Number(a.tested))
                .slice(0, PREVIEW);

            return (
                <li key={id}>
                    <button type="button" className={styles.category} onClick={() => onSelect(id)}>
                        <span className={styles.categoryIcons}>
                            {preview.map((integration) => (
                                <IntegrationIcon
                                    key={integration.slug}
                                    slug={integration.slug}
                                    label={integration.label}
                                    className={styles.categoryIcon}
                                />
                            ))}
                        </span>
                        <span className={styles.categoryName}>{label}</span>
                        <span className={styles.categoryCount}>
                            {guides.length} {guides.length === 1 ? "guide" : "guides"}
                        </span>
                    </button>
                </li>
            );
        })}
    </ul>
);
