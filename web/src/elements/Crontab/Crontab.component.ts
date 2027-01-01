/**
 * @file Implementation code for the Crontab component
 */

import Styles from "#elements/Crontab/Crontab.styles";
import { decodeCrontabResult, formatCrontabParseError } from "#elements/Crontab/decode";
import {
    type CrontabLanguageTag,
    crontabLocaleMatcher,
    loadCronstrueLocale,
} from "#elements/Crontab/locale/definitions";
import { localeCode } from "#elements/decorators/locale";
import { SlottedTemplateResult } from "#elements/types";

import { getInheritedLanguage } from "@goauthentik/core/locale/browser";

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
export class Crontab extends LitElement {
    public static readonly styles = [Styles];

    //#region Properties

    @localeCode({ matcher: crontabLocaleMatcher })
    public activeLanguageTag!: CrontabLanguageTag;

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

    public get label(): string {
        const result = decodeCrontabResult(this.value, this.activeLanguageTag);

        return result.ok ? result.description : formatCrontabParseError();
    }

    //#endregion

    //#region Lifecycle

    protected override scheduleUpdate(): void | Promise<unknown> {
        const pending = loadCronstrueLocale(this.activeLanguageTag);

        return pending
            ? pending.catch(() => undefined).then(() => super.scheduleUpdate())
            : super.scheduleUpdate();
    }

    //#endregion

    //#region Render

    protected override render(): SlottedTemplateResult {
        const result = decodeCrontabResult(this.value, this.activeLanguageTag);
        const text = result.ok ? result.description : formatCrontabParseError();
        const inherited = getInheritedLanguage(this);

        const matchesInherited = inherited
            ? result.ok && crontabLocaleMatcher.match(inherited) === result.languageTag
            : true;

        const fallbackLang =
            result.ok && (result.fellBack || !matchesInherited) ? result.languageTag : undefined;

        const description = html`<div part="description" lang=${ifDefined(fallbackLang)}>
            ${text}
        </div>`;

        if (this.compact) {
            return description;
        }

        return html`<code part="value">${this.value}</code>${description}`;
    }

    //#endregion
}
