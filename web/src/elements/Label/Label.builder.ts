import "#elements/ak-label";
import type { Status } from "./Label.component";

import type { SlottedTemplateResult, Spread } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, nothing } from "lit";

export interface LabelProps {
    icon?: string;
    color?: string;
    compact?: boolean;
    outline?: boolean;
    status?: Status;
}

export function akLabel(
    { compact, outline, ...properties }: LabelProps,
    content: SlottedTemplateResult = nothing,
) {
    const message = typeof content === "string" ? html`<span>${content}</span>` : content;
    // `?` prefix: spread() would otherwise stringify `false` to an attribute that still matches.
    const attributes: Spread = { ...properties, "?compact": compact, "?outline": outline };

    return html`<ak-label ${spread(attributes)}>${message}</ak-label>`;
}
