import type { SparkBar } from "./SparkBar.component";

import type { ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type SparkBarProps = ElementRest &
    Pick<SparkBar, "values"> &
    Partial<Pick<SparkBar, "size" | "color" | "label">>;

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-spark-bar element
 * @summary Helper function to create a SparkBar component programmatically
 *
 * @see {@link SparkBar} - The underlying web component
 */

export function akSparkBar({ values, size, color, label, ...rest }: SparkBarProps) {
    return html`<ak-spark-bar
        ${spread(rest)}
        .values=${values}
        size=${ifDefined(size)}
        color=${ifDefined(color)}
        label=${ifDefined(label)}
    ></ak-spark-bar>`;
}
