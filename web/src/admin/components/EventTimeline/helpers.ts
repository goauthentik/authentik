import type { EventModel, EventWithContext } from "#common/events";

import { EventActions } from "@goauthentik/api";

const DANGER_ACTIONS: ReadonlySet<string> = new Set([
    EventActions.AccessRequestDenied,
    EventActions.ConfigurationError,
    EventActions.LoginFailed,
    EventActions.PolicyException,
    EventActions.PropertyMappingException,
    EventActions.SystemException,
    EventActions.SystemTaskException,
]);

const WARNING_ACTIONS: ReadonlySet<string> = new Set([
    EventActions.AuthenticatorLocked,
    EventActions.ConfigurationWarning,
    EventActions.ImpersonationEnded,
    EventActions.ImpersonationStarted,
    EventActions.ModelDeleted,
    EventActions.ReviewOverdue,
    EventActions.SuspiciousRequest,
]);

export function actionSeverity(action: string): "danger" | "warning" | "info" {
    return (
        (DANGER_ACTIONS.has(action) && "danger") ||
        (WARNING_ACTIONS.has(action) && "warning") ||
        "info"
    );
}

/**
 * The name of the associated object, if there is one
 */
export function targetName({ context }: EventWithContext): string | undefined {
    const target = (context.model ?? context.authorized_application ?? context.secret) as
        | EventModel
        | undefined;

    return target?.name;
}
