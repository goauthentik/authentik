import { aki } from "#common/api/client";
import { plural } from "#common/ui/locale/plurals";

import { ChartCardStat, ChartCardWithStats } from "#elements/cards/ChartCardWithStats";

import { EventActions, EventsApi, EventVolume } from "@goauthentik/api";

import { ChartData, ChartDataset } from "chart.js";

import { msg, str } from "@lit/localize";
import { customElement } from "lit/decorators.js";

const issueActions: EventActions[] = [
    EventActions.SystemException,
    EventActions.SystemTaskException,
    EventActions.PolicyException,
    EventActions.PropertyMappingException,
];

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

function sumInWindow(data: EventVolume[], actions: EventActions[], from: Date, to: Date): number {
    return data
        .filter((v) => actions.includes(v.action) && v.time >= from && v.time < to)
        .reduce((sum, v) => sum + v.count, 0);
}

// Week-over-week total plus a formatted delta, e.g. "+24% vs previous week".
function weekOverWeek(
    data: EventVolume[],
    actions: EventActions[],
    direction: "up-good" | "up-bad",
    locale: string,
): Pick<ChartCardStat, "value" | "delta" | "tone"> {
    const now = new Date();
    const thisWeekStart = new Date(now.getTime() - WEEK_MS);
    const lastWeekStart = new Date(now.getTime() - 2 * WEEK_MS);

    const current = sumInWindow(data, actions, thisWeekStart, now);
    const previous = sumInWindow(data, actions, lastWeekStart, thisWeekStart);
    const diff = current - previous;

    let delta: string;

    if (previous === 0) {
        delta = plural(
            diff,
            {
                0: () =>
                    msg("No change vs previous week", {
                        id: "admin-overview.logins.delta.none",
                        desc: "Dashboard stat footnote when both this week and last week are zero.",
                    }),
                one: (formattedCount) =>
                    msg(str`${formattedCount} vs previous week`, {
                        id: "admin-overview.logins.delta.count.one",
                        desc: "Dashboard stat footnote: signed change in count since last week, e.g. +1.",
                    }),
                other: (formattedCount) =>
                    msg(str`${formattedCount} vs previous week`, {
                        id: "admin-overview.logins.delta.count.other",
                        desc: "Dashboard stat footnote: signed change in count since last week, e.g. +12.",
                    }),
            },
            { locale, signDisplay: "exceptZero" },
        );
    } else {
        const percent = new Intl.NumberFormat(locale, {
            style: "percent",
            signDisplay: "exceptZero",
            maximumFractionDigits: 0,
        });

        delta = msg(str`${percent.format(diff / previous)} vs previous week`, {
            id: "admin-overview.logins.delta.percent",
            desc: "Dashboard stat footnote: signed percent change since last week, e.g. +12%.",
        });
    }

    const tone =
        diff === 0
            ? undefined
            : (direction === "up-good" ? diff > 0 : diff < 0)
              ? "success"
              : "danger";

    return { value: current, delta, tone };
}

@customElement("ak-charts-admin-login-authorization")
export class AdminLoginAuthorizeChart extends ChartCardWithStats {
    public override label = msg("Sign-ins and authorizations over the last week (per 8 hours)", {
        id: "auth.metrics.sign-ins-authorizations-weekly.label",
        desc: "Dashboard chart title comparing sign-ins and application authorizations in 8-hour buckets.",
    });

    protected async apiRequest(): Promise<EventVolume[]> {
        return aki(EventsApi).eventsEventsVolumeList({
            actions: [
                EventActions.AuthorizeApplication,
                EventActions.Login,
                EventActions.LoginFailed,
                ...issueActions,
            ],
            // Two weeks, so stats can show a delta against the previous week.
            historyDays: 14,
        });
    }

    protected getStats(data: EventVolume[]): ChartCardStat[] {
        return [
            {
                label: msg("Successful sign-ins", {
                    id: "auth.metrics.sign-ins-successful.label",
                    desc: "Chart series label for successful user sign-ins.",
                }),
                ...weekOverWeek(data, [EventActions.Login], "up-good", this.activeLanguageTag),
            },
            {
                label: msg("Failed sign-ins", {
                    id: "auth.metrics.sign-ins-failed.label",
                    desc: "Chart series label for failed user sign-in attempts.",
                }),
                ...weekOverWeek(data, [EventActions.LoginFailed], "up-bad", this.activeLanguageTag),
            },
            {
                label: msg("Authorizations"),
                ...weekOverWeek(
                    data,
                    [EventActions.AuthorizeApplication],
                    "up-good",
                    this.activeLanguageTag,
                ),
            },
            {
                label: msg("Issues"),
                ...weekOverWeek(data, issueActions, "up-bad", this.activeLanguageTag),
                tooltip: msg("System exceptions, exceptions in tasks/policies/property mappings"),
            },
        ];
    }

    protected getChartDatasets(data: EventVolume[]): ChartData {
        const weekAgo = new Date(Date.now() - WEEK_MS);

        data = data.filter((v) => !issueActions.includes(v.action) && v.time >= weekAgo);

        const optsMap = new Map<EventActions, Partial<ChartDataset>>();

        optsMap.set(EventActions.AuthorizeApplication, {
            label: msg("Authorizations"),
            spanGaps: true,
            fill: "origin",
            cubicInterpolationMode: "monotone",
            tension: 0.4,
        });

        optsMap.set(EventActions.Login, {
            label: msg("Successful sign-ins", {
                id: "auth.metrics.sign-ins-successful.label",
                desc: "Chart series label for successful user sign-ins.",
            }),
            spanGaps: true,
            fill: "origin",
            cubicInterpolationMode: "monotone",
            tension: 0.4,
        });

        optsMap.set(EventActions.LoginFailed, {
            label: msg("Failed sign-ins", {
                id: "auth.metrics.sign-ins-failed.label",
                desc: "Chart series label for failed user sign-in attempts.",
            }),
            spanGaps: true,
            fill: "origin",
            cubicInterpolationMode: "monotone",
            tension: 0.4,
        });

        return this.eventVolume(data, {
            optsMap,
            padToDays: 7,
        });
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-charts-admin-login-authorization": AdminLoginAuthorizeChart;
    }
}
