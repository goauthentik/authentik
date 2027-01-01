export interface TreeViewItem {
    id: string | null;
    label: string;
    childItems: TreeViewItem[];
    parent?: TreeViewItem;
    level: number;
}
