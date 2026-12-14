import "#components/ak-event-info";
import { aki } from "#common/api/client";
import { EventWithContext } from "#common/events";
import { actionToLabel } from "#common/labels";
import "#elements/EmptyState";

import { toAdminInterface } from "#elements/router/core/interfaces";
import { PaginatedResponse, RowType, Table, TableColumn, Timestamp } from "#elements/table/Table";
import { SlottedTemplateResult } from "#elements/types";

import { EventGeo, renderEventUser } from "#admin/events/utils";

import { Event, EventsApi, EventsEventsListRequest } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit-html";
import { property } from "lit/decorators.js";

export abstract class SimpleEventTable extends Table<Event> {
    abstract apiParameters(): Promise<Partial<EventsEventsListRequest>>;

    pageSize = 10;

    @property()
    order = "-created";

    expandable = true;

    async apiEndpoint(): Promise<PaginatedResponse<Event>> {
        return aki(EventsApi).eventsEventsList({
            ...(await this.defaultEndpointConfig()),
            pageSize: this.pageSize,
            ...(await this.apiParameters()),
        });
    }

    protected override rowLabel(item: Event): string {
        return actionToLabel(item.action, item.context);
    }

    protected columns: TableColumn[] = [
        [msg("Action"), "action"],
        [msg("User"), "enabled"],
        [msg("Creation Date"), "created"],
        [msg("Client IP"), "client_ip"],
    ];

    row(item: EventWithContext): RowType[] {
        return [
            html`<div>
                    <a href=${toAdminInterface(`events/log/${item.pk}`)}
                        >${actionToLabel(item.action, item.context)}</a
                    >
                </div>
                <small>${item.app}</small>`,
            renderEventUser(item),
            [Timestamp(item.created), { style: "white-space: nowrap;" }],
            [
                html`<div>${item.clientIp || msg("-")}</div>
                    <small>${EventGeo(item)}</small>`,
                { style: "white-space: nowrap;" },
            ],
        ];
    }

    protected override renderExpanded(item: Event): SlottedTemplateResult {
        return html`<ak-event-info .event=${item as EventWithContext}></ak-event-info>`;
    }

    protected override renderEmpty(): SlottedTemplateResult {
        return super.renderEmpty(
            html`<ak-empty-state
                ><span>${msg("No Events found.")}</span>
                <div slot="body">${msg("No matching events could be found.")}</div>
            </ak-empty-state>`,
        );
    }
}
