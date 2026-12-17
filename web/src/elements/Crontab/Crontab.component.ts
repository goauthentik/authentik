/**
 * @file Implementation code for the Crontab component
 */

import Styles from "#elements/Crontab/Crontab.styles";
import { decodeCrontab } from "#elements/Crontab/decode";
import { loadCronstrueLocale } from "#elements/Crontab/locale/definitions";
import { WithLocale } from "#elements/mixins/locale";
import { SlottedTemplateResult } from "#elements/types";

import { html, LitElement } from "lit";
import { property } from "lit/decorators.js";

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
