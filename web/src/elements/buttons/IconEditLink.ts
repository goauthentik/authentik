import "#elements/ak-tooltip";
import type { SplitIconName } from "#elements/dialogs/shared";

import { msg, str } from "@lit/localize";
import { html } from "lit-html";

export interface IconEditLinkOptions {
    /**
     * The icon to show.
     */
    iconName?: string;
}

const isSplitIconName = (value: unknown): value is SplitIconName =>
    typeof value === "object" && value !== null && ("name" in value || "ariaName" in value);

const labelMaker = (noun: string, label?: string | null) =>
    label
        ? msg(str`Edit "${label}" ${noun}`, { id: "entity.edit.named" })
        : msg(str`Edit ${noun}`, { id: "entity.edit" });

/**
 * A row action that opens an edit page, rather than a modal over the table.
 *
 * A real link, so it carries a URL the row can be deep-linked by, opens in a new tab on
 * middle-click, and reaches the keyboard and screen readers as the navigation it is.
 *
 * @param href Where the link goes, from the feature's route descriptor.
 * @param noun The entity's singular name, for the label.
 * @param itemName The item's own name, to distinguish one row's action from another's.
 * @param options The icon to show.
 * @see {@linkcode IconEditButton} for the modal equivalent.
 */
export function IconEditLink(
    href: string,
    noun: string = msg("Object"),
    itemName: string | SplitIconName | null = null,
    { iconName = "fa-edit" }: IconEditLinkOptions = {},
) {
    const labels = isSplitIconName(itemName)
        ? [itemName.ariaName, itemName.name]
        : [itemName, itemName];

    const [ariaText, label] = labels.map((value) => labelMaker(noun, value));

    return html`<ak-tooltip placement="top">
        <a href=${href} aria-label=${ariaText} class="pf-c-button pf-m-plain">
            <i aria-hidden="true" class="fas ${iconName}"></i>
        </a>
        <span slot="tooltip">${label}</span>
    </ak-tooltip>`;
}
