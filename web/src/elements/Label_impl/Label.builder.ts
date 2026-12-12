import { type Status } from "./Label";

import type { SlottedTemplateResult, Spread } from "#elements/types";
import "#elements/Label";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";

export interface LabelProps {
    icon?: string;
    color?: string;
    compact?: boolean;
    outline?: boolean;
    status?: Status;
}

export function akLabel(
    { compact, outline, ...properties }: LabelProps,
    content: SlottedTemplateResult = null,
) {
    const message = typeof content === "string" ? html`<span>${content}</span>` : content;
    // `?` prefix: spread() would otherwise stringify `false` to an attribute that still matches.
    const attributes: Spread = { ...properties, "?compact": compact, "?outline": outline };

    return html`<ak-label ${spread(attributes)}>${message}</ak-label>`;
}
