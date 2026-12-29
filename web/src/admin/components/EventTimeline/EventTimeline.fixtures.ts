import { EventWithContext } from "#common/events";

import { EventInfoFixture, fixtures } from "#admin/components/EventInfo/EventInfo.fixtures";

const sample = (
    fixture: EventInfoFixture,
    created: Date,
    overrides: Partial<EventWithContext> = {},
): EventWithContext => ({
    ...fixtures[fixture],
    pk: `${fixture}-${created.getTime()}`,
    clientIp: "192.0.2.14",
    created,
    ...overrides,
});

// Local times, because the timeline groups by the viewer's day. Newest first.
export const timelineEvents: EventWithContext[] = [
    sample("modelUpdated", new Date(2026, 10, 10, 9, 42)),
    sample("modelCreated", new Date(2026, 10, 10, 9, 40)),
    sample("login", new Date(2026, 10, 10, 9, 31)),
    sample("loginFailed", new Date(2026, 10, 10, 9, 30), {
        user: { pk: 0, username: "AnonymousUser", is_anonymous: true },
    }),
    sample("systemException", new Date(2026, 10, 9, 17, 5)),
    sample("modelDeleted", new Date(2026, 10, 9, 16, 20), {
        user: {
            pk: 4,
            username: "bub",
            on_behalf_of: { pk: 1, username: "akadmin" },
        },
    }),
    sample("secretView", new Date(2026, 10, 9, 11, 2)),
    sample("unhandled", new Date(2026, 10, 9, 0, 1)),
];
