import PFCard from "@patternfly/patternfly/components/Card/card.css";

import { aki } from "#common/api/client";

import { EventChart } from "#elements/charts/EventChart";

import { EventsApi, EventsEventsListRequest, EventVolume } from "@goauthentik/api";

import { ChartData } from "chart.js";

import { css, CSSResult, html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-events-volume-chart")
export class EventVolumeChart extends EventChart {
    @property({ attribute: "with-map", type: Boolean })
    withMap = false;

    _query?: EventsEventsListRequest;

    @property({ attribute: false })
    set query(value: EventsEventsListRequest | undefined) {
        if (JSON.stringify(value) === JSON.stringify(this._query)) return;
        this._query = value;
        this.refreshHandler();
    }

    static styles: CSSResult[] = [
        ...super.styles,
        PFCard,
        css`
            :host([with-map]) .pf-c-card {
                height: 24rem;
            }
            .pf-c-card {
                height: 20rem;
            }
        `,
    ];

    protected apiRequest(): Promise<EventVolume[]> {
        return aki(EventsApi).eventsEventsVolumeList({
            historyDays: 7,
            ...this._query,
        });
    }

    protected getChartData(data: EventVolume[]): ChartData {
        return this.eventVolume(data, {
            padToDays: 7,
        });
    }

    render(): TemplateResult {
        return html`<div class="pf-c-card">
            <div class="pf-c-card__body">${super.render()}</div>
        </div>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-events-volume-chart": EventVolumeChart;
    }
}
