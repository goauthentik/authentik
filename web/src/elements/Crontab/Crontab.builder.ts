import "#elements/ak-crontab";
import { type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type CrontabProps = ElementRest & {
    value?: string;
    compact?: boolean;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-crontab element
 * @summary Helper function to create a Crontab component programmatically
 *
 * @see {@link Crontab} - The underlying web component
 */
export function akCrontab(options: CrontabProps = {}) {
    const { value, compact, ...rest } = options;

    return html`<ak-crontab
        ${spread(rest)}
        ?compact=${compact}
        value=${ifDefined(value)}
    ></ak-crontab>`;
}
