/**
 * @file Implementation code for the Crontab component
 */

import Styles from "#elements/Crontab_impl/Crontab.styles";
import { decodeCrontab } from "#elements/Crontab_impl/decode";
import { loadCronstrueLocale } from "#elements/Crontab_impl/locale/definitions";
import { WithLocale } from "#elements/mixins/locale";
import { SlottedTemplateResult, type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, LitElement } from "lit";
import { property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

/**
 * @element ak-crontab
 * @summary A crontab display
 *
 * @attr {string} value - The crontab entry to display as text
 * @attr {boolean} compact - Show only the description, without the crontab entry.
 *
 * See the `Crontab.root.css` file in this folder for the CSS Custom Properties that control the
 * appearance of this component.
 */

export class Crontab extends WithLocale(LitElement) {
    public static readonly styles = [Styles];

    /**
     * The crontab entry to display.
     */
    @property({ useDefault: true })
    public value = "* * * * *";

    /**
     * Show only the description, without the crontab entry.
     */
    @property({ type: Boolean })
    public compact = false;

    protected override scheduleUpdate(): void | Promise<unknown> {
        const pending = loadCronstrueLocale(this.activeLanguageTag);

        return pending ? pending.then(() => super.scheduleUpdate()) : super.scheduleUpdate();
    }

    public get label() {
        return decodeCrontab(this.value, this.activeLanguageTag);
    }

    protected override render(): SlottedTemplateResult {
        const content = this.compact
            ? html`<div part="natural">${this.label}</div>`
            : html`<code part="cronstring">${this.value}</code>
                  <div part="natural">${this.label}</div>`;

        return html`<div part="crontab">${content}</div>`;
    }
}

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
