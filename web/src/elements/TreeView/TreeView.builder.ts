import { type ElementRest } from "#elements/types";

import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type TreeViewProps = ElementRest & {
    label?: string;
    items?: string[];
    defaultActivePath?: string;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-treeview element
 * @summary Helper function to create a TreeView component programmatically
 *
 * @see {@link TreeView} - The underlying web component
 */
export function akTreeView(options: TreeViewProps = {}) {
    const { label, items, defaultActivePath, ...rest } = options;

    return html`<ak-treeview
        ${spread(rest)}
        label=${ifDefined(label)}
        .items=${items ?? []}
        default-active-path=${ifDefined(defaultActivePath)}
    ></ak-treeview>`;
}
