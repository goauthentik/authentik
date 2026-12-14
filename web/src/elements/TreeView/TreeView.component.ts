/**
 * @file Implementation code for the TreeView component
 */

import Styles from "./TreeView.styles";
import { TreeViewNode } from "./TreeViewNode.component";
import { type TreeViewItem } from "./types";

import { AKElement } from "#elements/Base";
import { SlottedTemplateResult } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";

import { msg } from "@lit/localize";
import { html } from "lit";
import { property } from "lit/decorators.js";

//#region Tree View Node

/**
 * @fires ak-refresh - When a node is selected
 *
 *   Selecting a node writes its path to the `path` search parameter and dispatches `ak-refresh`
 *   with `{ path }` in its detail.
 * @element ak-treeview
 * @summary A collapsible folder tree built from a flat list of separator-delimited paths.
 * &
 * @attr {string} label - Accessible name for the tree
 * @attr {string} default-active-path - Path of the node to select, and open the way to, on load
 *
 * @csspart tree - The tree's outer container
 * @csspart list - Each list of nodes
 * @csspart list-item - Each node's list item
 * @csspart content - The row holding a node
 * @csspart node - The clickable node
 * @csspart node-toggle - The expand/collapse button
 * @csspart node-toggle-icon - The expand/collapse chevron
 * @csspart node-icon - The folder icon
 * @csspart node-text - The node's label button
 *
 * See the `TreeView.root.css` file in this folder for the CSS Custom Properties that
 * control the appearance of this component.
 */
export class TreeView extends AKElement {
    static readonly styles = [Styles];

    @property({ type: String })
    public label: string | null = null;

    @property({ type: Array })
    public items: string[] = [];

    @property({ type: String, attribute: "default-active-path", useDefault: true })
    public defaultActivePath = "";

    @property({ attribute: false })
    public activeNode: TreeViewNode | null = null;

    protected separator = "/";

    public createNode(path: string[], parentItem: TreeViewItem, level: number): TreeViewItem {
        const id = path.shift() || null;
        const idx = parentItem.childItems.findIndex((item) => item.id === id);

        if (idx < 0) {
            const item: TreeViewItem = {
                id,
                label: id || "",
                childItems: [],
                level,
                parent: parentItem,
            };

            parentItem.childItems.push(item);

            if (path.length) {
                const child = this.createNode(path, item, level + 1);
                child.parent = item;
            }

            return item;
        }

        return this.createNode(path, parentItem.childItems[idx], level + 1);
    }

    protected parse(data: string[]): TreeViewItem {
        const rootItem: TreeViewItem = {
            id: null,
            label: msg("Root"),
            childItems: [],
            level: -1,
        };

        for (let i = 0; i < data.length; i++) {
            const path: string = data[i];
            const split: string[] = path.split(this.separator);

            this.createNode(split, rootItem, 0);
        }

        return rootItem;
    }

    protected override render(): SlottedTemplateResult {
        const rootItem = this.parse(this.items);

        return html`<div part="tree">
            <ul part="list" role="tree" aria-label=${ifPresent(this.label)}>
                <ak-treeview-node
                    .item=${rootItem}
                    active-path=${this.defaultActivePath}
                    open
                    separator=${this.separator}
                    .host=${this}
                ></ak-treeview-node>
            </ul>
        </div>`;
    }
}

//#endregion
