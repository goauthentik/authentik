/**
 * @file Implementation code for the SparkBar component
 */

import Styles from "./SparkBar.styles";

import { readJsonProperty } from "#elements/utils/readJsonProperty";

import { MutationController } from "@lit-labs/observers/mutation-controller.js";

import { html, PropertyValues, LitElement } from "lit";
import { property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";
import { styleMap } from "lit/directives/style-map.js";
export const sparkSizes = ["inline", "sm", "md", "lg", "fill"] as const;

export type SparkBarSize = (typeof sparkSizes)[number];

export const sparkColors = ["blue", "green", "cyan", "gold", "orange", "red"] as const;

export type SparkBarColor = (typeof sparkColors)[number];

const isNumberArray = (v: unknown): v is readonly number[] =>
    Array.isArray(v) && v.every((n) => typeof n === "number");

const validateNumberArray = (v: unknown): string | null =>
    isNumberArray(v) ? null : "must be an array of numbers";

/**
 * @property {number[]} values - the series to show. Highest value sets the maximum.
 * @element ak-spark-bar
 * @summary A bar-chart sparkline; a chart for a series of numbers.
 *
 * @attr {string} size - "inline" (sits on the current line of text), "sm", "md" (default), "lg", or
 *   "fill" (takes the parent's width and height; the parent must have a height)
 * @attr {string} color - "blue" (default), "green", "cyan", "gold", "orange", "red"
 * @attr {string} label - ARIA label.
 *
 * @csspart chart - The container for the bars
 * @csspart bar - Each bar
 *
 * See the `SparkBar.root.css` file in this folder for the CSS Custom Properties that control the
 * appearance of this component.
 */
export class SparkBar extends LitElement {
    static readonly styles = [Styles];

    @property({ attribute: false })
    public values: readonly number[] = [];

    // CSS-only
    @property({ type: String, reflect: true })
    public size?: SparkBarSize;

    // CSS-only
    @property({ type: String, reflect: true })
    public color?: SparkBarColor;

    @property({ type: String })
    public label?: string;

    protected parseAttempted = false;
    protected pendingScriptRead = false;

    protected _observer = new MutationController(this, {
        config: { childList: true, characterData: true, subtree: true },
        skipInitial: true,
        callback: () => {
            this.pendingScriptRead = true;
            this.requestUpdate();
        },
    });

    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);

        if (this.pendingScriptRead || (!this.parseAttempted && this.values.length === 0)) {
            this.pendingScriptRead = false;
            this.parseAttempted = true;

            const [values, warnings] = readJsonProperty(this, { values: validateNumberArray });

            if (warnings.length) {
                console.groupCollapsed("%c⚠️ warnings:", "color: orange; font-weight: bold;");
                console.table(warnings);
                console.groupEnd();
            }

            const value = values["values"];

            if (isNumberArray(value)) {
                this.values = value;
            }
        }
    }

    protected override render() {
        const heights = this.values.map((value) =>
            Number.isFinite(value) ? Math.max(value, 0) : 0,
        );

        // Show *at least* a flat line, not an empty space, when the values are zero.
        const max = Math.max(...heights, 0) || 1;

        return html`<div
            part="chart"
            role=${ifDefined(this.label ? "img" : undefined)}
            aria-label=${ifDefined(this.label || undefined)}
            aria-hidden=${ifDefined(this.label ? undefined : "true")}
        >
            ${heights.map(
                (height, index) =>
                    html`<div
                        part="bar"
                        title=${this.values[index]}
                        style=${styleMap({ height: `${(height / max) * 100}%` })}
                    ></div>`,
            )}
        </div>`;
    }
}
