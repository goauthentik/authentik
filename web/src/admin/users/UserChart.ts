import { aki } from "#common/api/client";

import { EventChart } from "#elements/charts/EventChart";

import { EventActions, EventsApi, EventVolume } from "@goauthentik/api";

import { ChartData } from "chart.js";

import { msg } from "@lit/localize";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-charts-user")
export class UserChart extends EventChart {
    @property()
    username?: string;

    protected async apiRequest(): Promise<EventVolume[]> {
        return aki(EventsApi).eventsEventsVolumeList({
            actions: [
                EventActions.Login,
                EventActions.LoginFailed,
                EventActions.AuthorizeApplication,
            ],
            username: this.username,
        });
    }

    protected getChartData(data: EventVolume[]): ChartData {
        return this.eventVolume(data, {
            optsMap: new Map([
                [
                    EventActions.LoginFailed,
                    {
                        label: msg("Failed sign-ins", {
                            id: "auth.metrics.sign-ins-failed.label",
                            desc: "Chart series label for failed user sign-in attempts.",
                        }),
                        spanGaps: true,
                    },
                ],
                [
                    EventActions.Login,
                    {
                        label: msg("Successful sign-ins", {
                            id: "auth.metrics.sign-ins-successful.label",
                            desc: "Chart series label for successful user sign-ins.",
                        }),
                        spanGaps: true,
                    },
                ],
                [
                    EventActions.AuthorizeApplication,
                    {
                        label: msg("Application authorizations"),
                        spanGaps: true,
                    },
                ],
            ]),
            padToDays: 7,
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-charts-user": UserChart;
    }
}
