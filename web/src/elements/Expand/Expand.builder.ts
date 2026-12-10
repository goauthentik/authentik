import "#elements/ak-expand";
import { type SlottedTemplateResult, type Spread } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html, nothing } from "lit";

export interface ExpandProps {
    expanded?: boolean;
    textOpen?: string;
    textClosed?: string;
}

export function akExpand(properties: ExpandProps, content: SlottedTemplateResult = nothing) {
    const message = typeof content === "string" ? html`<span>${content}</span>` : content;

    return html`<ak-expand ${spread(properties as Spread)}>${message}</ak-expand>`;
}
