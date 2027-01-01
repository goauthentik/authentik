import Styles from "./Timestamp.styles";

import { formatElapsedTime } from "#common/temporal";

import { AKElement } from "#elements/Base";
import { intersectionObserver } from "#elements/decorators/intersection-observer";
import { localeCode } from "#elements/decorators/locale";
import { ifPresent } from "#elements/utils/attributes";
import { dateProperty } from "#elements/utils/properties";

import { getRegionalLocale } from "@goauthentik/core/locale/browser";

import { SlotController } from "@patternfly/pfe-core/controllers/slot-controller.js";

import { msg } from "@lit/localize";
import { html, PropertyValues } from "lit";
import { customElement, property } from "lit/decorators.js";

/** Re-render interval when not in "per-seconds" mode */
const ELAPSED_REFRESH_SECONDS = 60;

@customElement("ak-timestamp")
export class AKTimestamp extends AKElement {
    static readonly styles = [Styles];

    @property(dateProperty)
    public get timestamp(): Date | null {
        return this.#timestamp;
    }

    public set timestamp(value: string | Date | number | null) {
        const date = value ? (value instanceof Date ? value : new Date(value)) : null;

        // An unparsable value returns an Invalid Date, which is truthy but still can't be formatted.
        this.#timestamp = date && !Number.isNaN(date.getTime()) ? date : null;
    }

    @intersectionObserver()
    public visible = false;

    @localeCode()
    public activeLanguageTag!: Intl.UnicodeBCP47LocaleIdentifier;

    @property({ type: Boolean, attribute: "hide-elapsed" })
    public hideElapsed: boolean = false;

    @property({ type: Boolean })
    public datetime: boolean = false;

    @property({ type: Boolean })
    public dateOnly: boolean = false;

    @property({ type: Boolean })
    public refresh: boolean = false;

    protected static reducedMotionMediaQuery: MediaQueryList | null = null;

    protected slots = new SlotController(this, { slots: [null] });

    #timestamp: Date | null = null;

    #interval = -1;
    #animationFrameID = -1;

    public connectedCallback(): void {
        super.connectedCallback();
        document.addEventListener("visibilitychange", this.startInterval);
    }

    public disconnectedCallback(): void {
        super.disconnectedCallback();
        document.removeEventListener("visibilitychange", this.startInterval);
        AKTimestamp.reducedMotionMediaQuery?.removeEventListener("change", this.startInterval);
        this.stopInterval();
        cancelAnimationFrame(this.#animationFrameID);
    }

    protected override updated(changed: PropertyValues<this>): void {
        super.updated(changed);

        if (changed.has("visible") || changed.has("timestamp") || changed.has("refresh")) {
            cancelAnimationFrame(this.#animationFrameID);
            this.#animationFrameID = requestAnimationFrame(this.startInterval);
        }
    }

    public stopInterval = () => {
        clearInterval(this.#interval);
    };

    public startInterval = () => {
        this.stopInterval();

        if (
            !this.timestamp ||
            !this.refresh ||
            document.visibilityState !== "visible" ||
            !this.visible
        ) {
            return;
        }

        if (!AKTimestamp.reducedMotionMediaQuery) {
            AKTimestamp.reducedMotionMediaQuery = matchMedia("(prefers-reduced-motion: reduce)");
        }

        AKTimestamp.reducedMotionMediaQuery.addEventListener("change", this.startInterval);

        const moment = this.timestamp.getTime();
        const start = Date.now();
        const { reducedMotionMediaQuery } = AKTimestamp;
        const updateInterval = ELAPSED_REFRESH_SECONDS * 1000;

        const startWithinInterval =
            start >= moment - updateInterval && start <= moment + updateInterval;

        // Adjust interval based on how close we are to the minute mark,
        // allowing the elapsed time to at first update every second for the first minute,
        // then every minute afterwards.

        if (startWithinInterval && !reducedMotionMediaQuery.matches) {
            this.#interval = setInterval(() => {
                if (!this.visible || document.visibilityState !== "visible") return;

                this.requestUpdate();

                const now = Date.now();

                if (now < moment - updateInterval || now > moment + updateInterval) {
                    this.startInterval();
                }
            }, 1000);
        } else {
            this.#interval = setInterval(() => {
                if (!this.visible || document.visibilityState !== "visible") return;

                this.requestUpdate();
            }, updateInterval);
        }
    };

    public render() {
        if (!this.timestamp || this.timestamp.getTime() === 0) {
            return html`<span role="time" aria-label=${msg("None")}>-</span>`;
        }

        const elapsed = formatElapsedTime(this.timestamp, undefined, this.activeLanguageTag);
        const regionalLocale = getRegionalLocale(this.activeLanguageTag);

        return html` <time
            datetime=${this.timestamp.toISOString()}
            aria-labelledby="timestamp-label"
            aria-describedby=${ifPresent(!this.hideElapsed, "elapsed")}
        >
            <div part="label" id="timestamp-label" ?hidden=${!this.slots.hasSlotted(null)}>
                <slot></slot>
            </div>
            ${
                !this.hideElapsed
                    ? html`<div part="elapsed" id="elapsed">${elapsed}</div>
                          <br />`
                    : null
            }
            ${
                this.datetime
                    ? html`<small part="datetime" id="datetime"
                          >${
                              this.dateOnly
                                  ? this.timestamp.toLocaleDateString(regionalLocale)
                                  : this.timestamp.toLocaleString(regionalLocale)
                          }</small
                      >`
                    : null
            }
        </time>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-timestamp": AKTimestamp;
    }
}
