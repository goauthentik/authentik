import { OutgoingSyncDeleteAction } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit-html";
import "#components/ak-radio-input";

export function userDeleteAction(value: OutgoingSyncDeleteAction | undefined) {
    return html`<ak-radio-input
        name="userDeleteAction"
        label=${msg("User deletion action")}
        required
        .options=${[
            {
                label: msg("Delete"),
                value: OutgoingSyncDeleteAction.Delete,
                default: true,
                description: html`${msg("User is deleted")}`,
            },
            {
                label: msg("Suspend"),
                value: OutgoingSyncDeleteAction.Suspend,
                description: html`${msg(
                    "User is suspended, and connection to user in authentik is removed.",
                    { id: "providers.user-deletion.suspend.description" },
                )}`,
            },
            {
                label: msg("Do Nothing"),
                value: OutgoingSyncDeleteAction.DoNothing,
                description: html`${msg("The connection is removed but the user is not modified")}`,
            },
        ]}
        .value=${value}
        help=${msg("Determines what authentik will do when a User is deleted.")}
    >
    </ak-radio-input>`;
}

export function groupDeleteAction(value: OutgoingSyncDeleteAction | undefined) {
    return html`<ak-radio-input
        name="groupDeleteAction"
        label=${msg("Group deletion action")}
        required
        .options=${[
            {
                label: msg("Delete"),
                value: OutgoingSyncDeleteAction.Delete,
                default: true,
                description: html`${msg("Group is deleted")}`,
            },
            {
                label: msg("Do Nothing"),
                value: OutgoingSyncDeleteAction.DoNothing,
                description: html`${msg(
                    "The connection is removed but the group is not modified",
                )}`,
            },
        ]}
        .value=${value}
        help=${msg("Determines what authentik will do when a Group is deleted.")}
    >
    </ak-radio-input>`;
}
