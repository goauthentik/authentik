/**
 * @file Barrel file and default registry ('ak-treeview', 'ak-treeview-node') for the TreeView
 *   component
 */

import { akTreeView, type TreeViewProps } from "./TreeView/TreeView.builder";
import { TreeView } from "./TreeView/TreeView.component";
import { TreeViewNode } from "./TreeView/TreeViewNode.component";
import { type TreeViewItem } from "./TreeView/types";

export { akTreeView, TreeView, TreeViewNode };
export type { TreeViewItem, TreeViewProps };

window.customElements.define("ak-treeview-node", TreeViewNode);
window.customElements.define("ak-treeview", TreeView);

declare global {
    interface HTMLElementTagNameMap {
        "ak-treeview": TreeView;
        "ak-treeview-node": TreeViewNode;
    }
}
