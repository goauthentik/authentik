import { EventActions } from "@goauthentik/api";

import { msg } from "@lit/localize";

const EventActionLabelRecord: { [key in EventActions]?: string } = {
    [EventActions.Login]: msg("Sign-in", {
        id: "events.map.kind.login.label",
        desc: "Event type: a user signed in.",
    }),
    [EventActions.LoginFailed]: msg("Failed sign-in", {
        id: "events.map.kind.login-failed.label",
        desc: "Event type: a sign-in attempt failed.",
    }),
    [EventActions.Logout]: msg("Sign-out", {
        id: "events.map.kind.logout.label",
        desc: "Event type: a user signed out.",
    }),
    [EventActions.AuthorizeApplication]: msg("Authorize Application", {
        id: "events.map.kind.authorize-application.label",
    }),
    [EventActions.UnknownDefaultOpenApi]: msg("Other", { id: "events.map.kind.other.label" }),
};

export function formatEventAction(action?: string): string {
    const formatter = EventActionLabelRecord[action as EventActions];

    // Anything unmapped (or missing) reads as the catch-all bucket.
    return formatter || EventActionLabelRecord[EventActions.UnknownDefaultOpenApi]!;
}
