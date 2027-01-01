import { HorizontalLightComponent } from "./HorizontalLightComponent.js";

import { decodeCrontab } from "#elements/Crontab/decode";
import {
    type CrontabLanguageTag,
    crontabLocaleMatcher,
    loadCronstrueLocale,
} from "#elements/Crontab/locale/definitions";
import { localeCode } from "#elements/decorators/locale";
import { SlottedTemplateResult } from "#elements/types";

import { html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";
import { live } from "lit/directives/live.js";

/**
 * @element ak-cron-input
 * @summary A crontab text input that describes the schedule in readable text as the user types.
 */
@customElement("ak-cron-input")
export class AKCronInput extends HorizontalLightComponent<string> {
    //#region Properties

    @localeCode({ matcher: crontabLocaleMatcher })
    public activeLanguageTag!: CrontabLanguageTag;

    /**
     * The crontab entry, in the five-field format the server accepts.
     */
    @property({ type: String })
    public value = "";

    /**
     * Whether the user can edit the entry.
     */
    @property({ type: Boolean, attribute: "readonly" })
    public readOnly = false;

    public get decode(): string {
        return decodeCrontab(this.value, this.activeLanguageTag);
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

    //#region Listeners

    #inputListener = (ev: InputEvent): void => {
        this.value = (ev.target as HTMLInputElement).value;
    };

    //#endregion

    //#region Render

    protected override renderControl(): SlottedTemplateResult {
        return html`<input
            type="text"
            name=${this.name}
            @input=${this.#inputListener}
            id=${ifDefined(this.fieldID)}
            .value=${live(this.value)}
            class="pf-c-form-control pf-m-monospace"
            aria-describedby=${this.helpID}
            autocomplete="off"
            spellcheck="false"
            ?required=${this.required}
            ?readonly=${this.readOnly}
            ?autofocus=${this.autofocus}
            ${this.autofocusTarget.toRef()}
        />`;
    }

    protected override renderHelp(): SlottedTemplateResult {
        if (!this.value?.trim()) {
            return null;
        }

        return html`<p class="pf-c-form__helper-text">${this.decode}</p>`;
    }

    //#endregion
}

export default AKCronInput;

declare global {
    interface HTMLElementTagNameMap {
        "ak-cron-input": AKCronInput;
    }
}
