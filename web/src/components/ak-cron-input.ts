import { HorizontalLightComponent } from "./HorizontalLightComponent.js";

import { decodeCrontab } from "#elements/Crontab_impl/decode";
import { loadCronstrueLocale } from "#elements/Crontab_impl/locale/definitions";
import { WithLocale } from "#elements/mixins/locale";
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
export class AKCronInput extends WithLocale(HorizontalLightComponent<string>) {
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

    protected override scheduleUpdate(): void | Promise<unknown> {
        const pending = loadCronstrueLocale(this.activeLanguageTag);

        return pending ? pending.then(() => super.scheduleUpdate()) : super.scheduleUpdate();
    }

    #inputListener(ev: InputEvent) {
        this.value = (ev.target as HTMLInputElement).value;
    }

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

    public get decode() {
        return decodeCrontab(this.value, this.activeLanguageTag);
    }

    protected override renderHelp(): SlottedTemplateResult {
        if (!this.value?.trim()) {
            return null;
        }

        return html`<p class="pf-c-form__helper-text">${this.decode}</p>`;
    }
}

export default AKCronInput;

declare global {
    interface HTMLElementTagNameMap {
        "ak-cron-input": AKCronInput;
    }
}
