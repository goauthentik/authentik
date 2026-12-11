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
 * @csspart value - The crontab entry.
 * @csspart description - The readable description of the entry.
 *
 * @cssprop --ak-crontab--Direction - Stacks the parts (`column`) or lines them up (`row`).
 * @cssprop --ak-crontab--Gap - Space between the parts.
 * @cssprop --ak-crontab--BackgroundColor
 * @cssprop --ak-crontab--WordBreak
 * @cssprop --ak-crontab--value--Color
 * @cssprop --ak-crontab--value--FontSize
 * @cssprop --ak-crontab--value--FontStyle
 * @cssprop --ak-crontab--description--Color
 * @cssprop --ak-crontab--description--FontSize
 * @cssprop --ak-crontab--description--FontStyle
 * @cssprop --ak-crontab--description--MaxWidth
 *
 * The defaults live in `Crontab.root.css`.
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
        const description = html`<div part="description">${this.label}</div>`;

        if (this.compact) {
            return description;
        }

        return html`<code part="value">${this.value}</code>${description}`;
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
