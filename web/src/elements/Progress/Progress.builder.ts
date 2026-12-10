import "#elements/ak-progress";
import type { Progress, ProgressSize } from "./Progress.component";

import type { ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, nothing, TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type ProgressProps = ElementRest &
    Partial<
        Pick<Progress, "variant" | "severity" | "min" | "max" | "value" | "oneWay" | "displayValue">
    > & {
        size?: ProgressSize;
        label?: string | TemplateResult;
    };

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-progress element
 * @summary Helper function to create a Progress component programmatically
 *
 * @see {@link Progress} - The underlying web component
 */
export function akProgress(options: ProgressProps) {
    const { variant, size, severity, min, max, value, oneWay, displayValue, label, ...rest } =
        options;

    // Route around a bug in lit-analyzer about passing undefined to a property that has a default.
    const others = {
        ...rest,
        ...(displayValue ? { ".displayValue": displayValue } : {}),
    };

    return html`
        <ak-progress
            ${spread(others)}
            variant=${ifDefined(variant)}
            size=${ifDefined(size)}
            severity=${ifDefined(severity)}
            ?one-way=${oneWay}
            min=${ifDefined(min)}
            max=${ifDefined(max)}
            value=${ifDefined(value)}
        >
            ${label ? html`<div slot="label">${label}</div>` : nothing}
        </ak-progress>
    `;
}
