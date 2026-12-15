import "#elements/EmptyState";
import "chartjs-adapter-date-fns";
import { APIError, parseAPIResponseError, pluckErrorDetail } from "#common/errors/network";
import { AKRefreshEvent } from "#common/events";
import { formatElapsedTime } from "#common/temporal";

import { AKElement } from "#elements/Base";
import Styles from "#elements/charts/Chart.css";
import { listen } from "#elements/decorators/listen";
import { SlottedTemplateResult } from "#elements/types";

import {
    ArcElement,
    BarController,
    BarElement,
    Chart,
    ChartConfiguration,
    ChartData,
    ChartOptions,
    ChartType,
    DoughnutController,
    Filler,
    Legend,
    LinearScale,
    LineController,
    LineElement,
    Plugin,
    PointElement,
    Tick,
    TimeScale,
    TimeSeriesScale,
    Tooltip,
} from "chart.js";

import { msg } from "@lit/localize";
import { CSSResult, html, PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { createRef, ref } from "lit/directives/ref.js";

Chart.register(Legend, Tooltip);
Chart.register(LineController, BarController, DoughnutController);
Chart.register(ArcElement, BarElement, PointElement, LineElement);
Chart.register(TimeScale, TimeSeriesScale, LinearScale, Filler);

export abstract class AKChart<T> extends AKElement {
    public static override styles: CSSResult[] = [Styles];

    public override role = "figure";

    /**
     * Make an API request to fetch the raw data for the chart.
     */
    protected abstract apiRequest(): Promise<T>;

    /**
     * Get the chart data for the given raw data.
     *
     * @param data The raw data returned from the API.
     *
     * @returns The chart data formatted for Chart.js
     */
    protected abstract getChartData(data: T): ChartData;

    @state()
    protected chart: Chart | null = null;

    @state()
    protected error: APIError | null = null;

    @property({ type: String })
    public chartType: ChartType = "bar";

    protected canvasRef = createRef<HTMLCanvasElement>();

    // #region Event Listeners

    @listen(AKRefreshEvent)
    protected refreshHandler(): Promise<void> {
        this.error = null;

        return this.apiRequest()
            .then((data: T) => {
                if (!this.chart) return;

                this.chart.data = this.getChartData(data);
                this.chart.update();
            })
            .catch(async (error: unknown) => {
                this.error = await parseAPIResponseError(error);
            });
    }

    @listen("resize", { target: window })
    protected resizeHandler(): void {
        if (!this.chart) {
            return;
        }

        return this.chart.resize();
    }

    // #endregion

    // #region Chart Configuration

    protected getPlugins(): Plugin[] {
        return [];
    }

    protected timeTickCallback = (
        _tickValue: string | number,
        index: number,
        ticks: Tick[],
    ): string => {
        const valueStamp = ticks[index];

        return formatElapsedTime(new Date(valueStamp.value));
    };

    /**
     * Read the current theme's text color from this element's computed style.
     */
    protected getTextColor(): string {
        return getComputedStyle(this).getPropertyValue("--pf-global--Color--100").trim();
    }

    /**
     * Read the current theme's tick color from this element's computed style.
     */
    protected getTickColor(): string {
        return getComputedStyle(this).getPropertyValue("--pf-global--Color--200").trim();
    }

    protected getOptions(): ChartOptions {
        const textColor = this.getTextColor();
        const tickColor = this.getTickColor();

        return {
            maintainAspectRatio: false,
            responsive: true,
            color: textColor,
            scales: {
                x: {
                    type: "timeseries",
                    display: true,
                    ticks: {
                        callback: this.timeTickCallback,
                        autoSkip: true,
                        maxTicksLimit: 8,
                        maxRotation: 0,
                        color: tickColor,
                    },
                    stacked: true,
                    grid: {
                        display: false,
                    },
                    offset: true,
                },
                y: {
                    type: "linear",
                    display: true,
                    stacked: true,
                    ticks: {
                        color: tickColor,
                    },
                    grid: {
                        display: false,
                    },
                },
            },
        };
    }

    // #endregion

    // #region Lifecycle

    protected initialize(): Promise<void> {
        return this.apiRequest()
            .then((data) => {
                const canvas = this.canvasRef.value;

                if (!canvas) {
                    console.warn("Failed to get canvas element");

                    return;
                }

                const ctx = canvas.getContext("2d");

                if (!ctx) {
                    console.warn("failed to get 2d context");

                    return;
                }

                this.chart = this.createChart(data, ctx);
            })
            .catch(async (error: unknown) => {
                const parsedError = await parseAPIResponseError(error);
                this.error = parsedError;
            });
    }

    protected createChart(data: T, ctx: CanvasRenderingContext2D): Chart {
        const config: ChartConfiguration = {
            type: this.chartType,
            data: this.getChartData(data),
            options: this.getOptions(),
            plugins: this.getPlugins(),
        };

        return new Chart(ctx, config);
    }

    protected override firstUpdated(): void {
        this.initialize();
    }

    protected override updated(changedProperties: PropertyValues<this>): void {
        super.updated(changedProperties);

        if (this.chart && changedProperties.has("activeTheme")) {
            this.chart.options = this.getOptions();
            this.chart.update();
        }
    }

    // #endregion

    // #region Rendering

    protected renderPreamble() {
        if (this.error) {
            return html`<ak-empty-state icon="fa-times"
                ><span>${msg("Failed to fetch data.")}</span>
                <p slot="body">${pluckErrorDetail(this.error)}</p>
            </ak-empty-state>`;
        }

        if (!this.chart) {
            return html`<ak-empty-state loading></ak-empty-state>`;
        }

        return null;
    }

    protected override render(): SlottedTemplateResult {
        return html`<div class="canvas-container">
            ${this.renderPreamble()}
            <canvas
                ${ref(this.canvasRef)}
                role="img"
                aria-label=${msg("Chart")}
                style="${!this.chart ? "display: none;" : ""}"
            ></canvas>
        </div>`;
    }

    // #endregion
}
