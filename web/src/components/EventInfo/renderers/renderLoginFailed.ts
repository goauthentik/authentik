import { renderDefault } from "../EventInfo.shared";

import { EventWithContext } from "#common/events";

import { msg, str } from "@lit/localize";
import { html } from "lit";

export const renderLoginFailed = (event: EventWithContext) =>
    html` <div class="pf-c-card__title">
            ${msg(str`Attempted to sign in as ${event.context.username}`, { id: "auth.events.sign-in-failed.detail", desc: "Event detail for a failed sign-in, naming the username that was tried." })}
        </div>
        <ak-expand>${renderDefault(event)}</ak-expand>`;
