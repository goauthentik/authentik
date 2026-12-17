/**
 * @file Contains various label maps for API enums and other values that we want to display in the
 *   UI.
 */

import {
    EventContext,
    isContextWithModel,
    isEventContextWithReason,
    LoginFailedReason,
} from "./events";

import { MessageFormatter } from "#common/ui/locale/format";

import {
    Device,
    DeviceChallenge,
    DeviceClassesEnum,
    EventActions,
    IntentEnum,
    ModelEnum,
    SeverityEnum,
    UserTypeEnum,
} from "@goauthentik/api";

import { msg, str } from "@lit/localize";

const IntentLabelRecord: Record<IntentEnum, string> = {
    [IntentEnum.Api]: msg("API Access"),
    [IntentEnum.AppPassword]: msg("App password"),
    [IntentEnum.Recovery]: msg("Recovery"),
    [IntentEnum.Verification]: msg("Verification"),
    [IntentEnum.UnknownDefaultOpenApi]: msg("Unknown intent"),
};

const defaultIntent = IntentLabelRecord[IntentEnum.Api];

export function formatIntentLabel(intent: IntentEnum | string | null | undefined): string {
    const label = IntentLabelRecord[intent as IntentEnum];

    return label ?? intent ?? defaultIntent;
}

const LoginFailedReasonRecord: Record<LoginFailedReason, MessageFormatter<string>> = {
    [LoginFailedReason.IncorrectPassword]: () => msg("Incorrect password"),
    [LoginFailedReason.AccountInactive]: () => msg("Account inactive"),
    [LoginFailedReason.MFAInvalidOTP]: () => msg("Invalid OTP code"),
    [LoginFailedReason.MFAWebAuthnFailed]: () => msg("WebAuthn assertion failed"),
    [LoginFailedReason.MFADuoDenied]: () => msg("Duo denied access"),
};

export function formatEventContextReason(reason?: LoginFailedReason): string {
    const formatter = reason ? LoginFailedReasonRecord[reason] : null;
    return formatter?.() || msg("unknown");
}

export const EventActionLabelRecord: Record<
    EventActions,
    MessageFormatter<string, [context?: EventContext]>
> = {
    [EventActions.Login]: () => msg("Login"),
    [EventActions.LoginFailed]: (context?: EventContext) => {
        if (!isEventContextWithReason(context)) {
            return msg("Failed login");
        }
        return msg(str`Failed login: (${formatEventContextReason(context.reason)})`);
    },
    [EventActions.Logout]: () => msg("Logout"),
    [EventActions.UserWrite]: () => msg("User was written to"),
    [EventActions.UserOffboarded]: () => msg("User was offboarded"),
    [EventActions.UserExpirationWarning]: () =>
        msg("User will be offboarded due to inactivity", {
            id: "user-expiration.event.warning",
        }),
    [EventActions.SuspiciousRequest]: () => msg("Suspicious request"),
    [EventActions.PasswordSet]: () => msg("Password set"),
    [EventActions.AuthenticatorLocked]: () =>
        msg("Authenticator locked", {
            id: "events.authenticator-locked.label",
        }),
    [EventActions.AuthenticatorUnlocked]: () =>
        msg("Authenticator unlocked", {
            id: "events.authenticator-unlocked.label",
        }),
    [EventActions.SecretView]: () => msg("Secret was viewed"),
    [EventActions.SecretRotate]: () => msg("Secret was rotated"),
    [EventActions.InvitationUsed]: () => msg("Invitation used"),
    [EventActions.AuthorizeApplication]: () => msg("Application authorized"),
    [EventActions.SourceLinked]: () => msg("Source linked"),
    [EventActions.ImpersonationStarted]: () => msg("Impersonation started"),
    [EventActions.ImpersonationEnded]: () => msg("Impersonation ended"),
    [EventActions.FlowExecution]: () => msg("Flow execution"),
    // These are different: look closely.
    [EventActions.PolicyExecution]: () => msg("Policy execution"),
    [EventActions.PolicyException]: () => msg("Policy exception"),
    [EventActions.PropertyMappingException]: () => msg("Property Mapping exception"),
    // These are different: look closely.
    [EventActions.SystemTaskExecution]: () => msg("System task execution"),
    [EventActions.SystemTaskException]: () => msg("System task exception"),
    [EventActions.SystemException]: () => msg("General system exception"),
    [EventActions.ConfigurationError]: () => msg("Configuration error"),
    [EventActions.ConfigurationWarning]: () => msg("Configuration warning"),
    [EventActions.ModelCreated]: (context?: EventContext) => {
        if (!isContextWithModel(context)) {
            return msg("Model created");
        }

        return msg(str`Model created (${context.model.model_name})`);
    },
    [EventActions.ModelUpdated]: (context?: EventContext) => {
        if (!isContextWithModel(context)) {
            return msg("Model updated");
        }

        return msg(str`Model updated (${context.model.model_name})`);
    },
    [EventActions.ModelDeleted]: (context?: EventContext) => {
        if (!isContextWithModel(context)) {
            return msg("Model deleted");
        }

        return msg(str`Model deleted (${context.model.model_name})`);
    },
    [EventActions.EmailSent]: () => msg("Email sent"),
    [EventActions.UpdateAvailable]: () => msg("Update available"),
    [EventActions.ExportReady]: () => msg("Data export ready"),
    [EventActions.ReviewInitiated]: () => msg("Review initiated"),
    [EventActions.ReviewOverdue]: () => msg("Review overdue"),
    [EventActions.ReviewAttested]: () => msg("Review attested"),
    [EventActions.ReviewCompleted]: () => msg("Review completed"),
    [EventActions.AccessRequestCreated]: () => msg("Access request created"),
    [EventActions.AccessRequestApproved]: () => msg("Access request approved"),
    [EventActions.AccessRequestDenied]: () => msg("Access request denied"),
    [EventActions.AccessRequestRevoked]: () => msg("Access request revoked"),
    [EventActions.RequiredActionCompleted]: () =>
        msg("Required action completed", {
            id: "events.action.required-action-completed.label",
        }),
    [EventActions.UnknownDefaultOpenApi]: () => msg("Unknown action"),
    [EventActions.Custom]: () => msg("Custom action"),
};

export function actionToLabel(action?: string, context?: EventContext): string {
    const formatter = action ? EventActionLabelRecord[action as EventActions] : null;

    return formatter?.(context) ?? action ?? "";
}

const SeverityEnumLabelRecord: Record<SeverityEnum, string> = {
    [SeverityEnum.Alert]: msg("Alert"),
    [SeverityEnum.Notice]: msg("Notice"),
    [SeverityEnum.Warning]: msg("Warning"),
    [SeverityEnum.UnknownDefaultOpenApi]: msg("Unknown severity"),
};

const defaultSeverityLabel = SeverityEnumLabelRecord[SeverityEnum.UnknownDefaultOpenApi];

export function severityToLabel(severity: SeverityEnum | null | undefined): string {
    const formatter = severity ? SeverityEnumLabelRecord[severity] : null;

    return formatter ?? severity ?? defaultSeverityLabel;
}

export function severityToLevel(severity?: SeverityEnum | null): string {
    switch (severity) {
        case SeverityEnum.Warning:
            return "pf-m-warning";
        case SeverityEnum.Alert:
            return "pf-m-danger";
    }

    return "pf-m-info";
}

/**
 * @todo Add verbose_name field to now vendored OTP devices
 * @todo We seem to have these constants in the `ModelEnum` object in lowercase.
 */
const DeviceTypeLabelRecord: Record<string, MessageFormatter<string, [context?: EventContext]>> = {
    [ModelEnum.AuthentikStagesAuthenticatorStaticStaticdevice]: () => msg("Static Tokens"),
    [ModelEnum.AuthentikStagesAuthenticatorTotpTotpdevice]: () => msg("TOTP Device"),
};

export function formatDeviceTypeName(device: Device) {
    const deviceType = device.type;
    const normalizedKey = deviceType.toLowerCase();

    const value = DeviceTypeLabelRecord[normalizedKey] || DeviceTypeLabelRecord[deviceType];

    return value?.() ?? device?.verboseName ?? msg("Unknown device type");
}

export function formatDeviceChallengeMessage(deviceChallenge?: DeviceChallenge | null): string {
    switch (deviceChallenge?.deviceClass) {
        case DeviceClassesEnum.Email: {
            const { email } = deviceChallenge.challenge;

            return email
                ? msg(str`A code has been sent to your address: ${email}`)
                : msg("A code has been sent to your email address.");
        }
        case DeviceClassesEnum.Sms:
            return msg("A one-time use code has been sent to you via SMS text message.");
        case DeviceClassesEnum.Totp:
            return msg("Open your authenticator app to retrieve a one-time use code.");
        case DeviceClassesEnum.Static:
            return msg("Enter a one-time recovery code for this user.");
    }

    return msg("Enter the code from your authenticator device.");
}

const UserTypeLabelRecord: Record<UserTypeEnum, string> = {
    [UserTypeEnum.Internal]: msg("Internal"),
    [UserTypeEnum.External]: msg("External"),
    [UserTypeEnum.ServiceAccount]: msg("Service account"),
    [UserTypeEnum.InternalServiceAccount]: msg("Service account (internal)"),
    [UserTypeEnum.UnknownDefaultOpenApi]: msg("Unknown user type"),
};

const defaultUserTypeLabel = UserTypeLabelRecord[UserTypeEnum.UnknownDefaultOpenApi];

export function userTypeToLabel(type?: UserTypeEnum): string {
    const formatter = type ? UserTypeLabelRecord[type] : null;

    return formatter ?? type ?? defaultUserTypeLabel;
}
