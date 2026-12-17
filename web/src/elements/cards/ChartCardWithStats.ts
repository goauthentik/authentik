import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFFlex from "@patternfly/patternfly/layouts/Flex/flex.css";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";

import CardStyles from "#elements/cards/AggregateCard.css";
import Styles from "#elements/cards/ChartCardWithStats.css";
import { EventChart } from "#elements/charts/EventChart";
import { WithLocale } from "#elements/mixins/locale";
import { SlottedTemplateResult } from "#elements/types";

import { EventVolume } from "@goauthentik/api";

import { ChartData } from "chart.js";

import { CSSResult, html, nothing } from "lit";
import { property, state } from "lit/decorators.js";

export interface ChartCardStat {
    label: string;
    value: number;
    delta?: string;
    tone?: "success" | "danger" | "warning";
    tooltip?: string;
}

/**
 * Abstract base class for an event-volume chart with a row of big-number
 * stats above it, rendered in an `ak-aggregate-card`-styled shell.
 *
 * Subclasses implement `apiRequest`/`getStats`/`getChartDatasets` the same
 * way an `EventChart` subclass implements `apiRequest`/`getChartData`.
 */
export abstract class ChartCardWithStats extends WithLocale(EventChart) {
    public static styles: CSSResult[] = [
        // ---
        ...EventChart.styles,
        PFCard,
        PFFlex,
        CardStyles,
        Styles,
    ];

    @property({ type: String })
    public icon: string | null = null;

    @property({ type: String })
    public label: string | null = null;

    @property({ type: String })
    public headerLink: string | null = null;

    @state()
    protected stats: ChartCardStat[] = [];

    protected abstract getStats(data: EventVolume[]): ChartCardStat[];
    protected abstract getChartDatasets(data: EventVolume[]): ChartData;

    protected getChartData(data: EventVolume[]): ChartData {
        this.stats = this.getStats(data);

        return this.getChartDatasets(data);
    }

    protected renderStats(): SlottedTemplateResult {
        if (!this.stats.length) {
            // Reserve the row's height while loading so the chart doesn't jump
            return html`<div class="stats-row" aria-hidden="true" style="visibility: hidden">
                <div class="stat">
                    <span class="stat-label">&nbsp;</span>
                    <span class="stat-value">&nbsp;</span>
                    <span class="stat-delta">&nbsp;</span>
                </div>
            </div>`;
        }

        const formatter = new Intl.NumberFormat(this.activeLanguageTag);

        return html`<div class="stats-row">
            ${this.stats.map(
                (stat) =>
                    html`<div class="stat">
                        ${
                            stat.tooltip
                                ? html`<pf-tooltip content=${stat.tooltip}>
                                      <span class="stat-label">${stat.label}</span>
                                  </pf-tooltip>`
                                : html`<span class="stat-label">${stat.label}</span>`
                        }
                        <span class="stat-value">${formatter.format(stat.value)}</span>
                        ${
                            stat.delta
                                ? html`<span
                                      class="stat-delta ${stat.tone ? `pf-m-${stat.tone}` : ""}"
                                      >${stat.delta}</span
                                  >`
                                : nothing
                        }
                    </div>`,
            )}
        </div>`;
    }

    protected override render(): SlottedTemplateResult {
        return html`<section class="pf-c-card">
            <header class="pf-c-card__header pf-l-flex pf-m-justify-content-space-between">
                <h1 class="pf-c-card__title">
                    ${this.icon ? html`<i aria-hidden="true" class="${this.icon}"></i>` : nothing}
                    <span>${this.label || nothing}</span>
                    ${
                        this.headerLink
                            ? html`<a href="${this.headerLink}"
                                  ><i aria-hidden="true" class="fa fa-link"></i
                              ></a>`
                            : nothing
                    }
                </h1>
            </header>
            <div class="pf-c-card__body chart-card-body">
                ${this.renderStats()}
                <div class="chart-slot">${super.render()}</div>
            </div>
        </section>`;
    }
}
