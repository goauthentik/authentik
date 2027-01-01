/**
 * @file ShadowDOM CSS for the TreeView component
 *   The nodes render into their own light DOM inside this shadow root, so these rules reach every
 *   level of the tree. Each list item carries `--ak-c-tree-view__node--depth` (0 for the root) in
 *   its inline style; indentation and guide positions are computed from it.
 */

import { css } from "lit";

export const styles = css`
    *,
    *::before,
    *::after {
        box-sizing: border-box;
    }

    :host {
        display: block;
    }

    ak-treeview-node {
        display: block;
    }

    [part="tree"] {
        padding-block-start: var(--ak-c-tree-view--PaddingTop);
        padding-block-end: var(--ak-c-tree-view--PaddingBottom);
    }

    [part="list"] {
        margin: 0;
        padding: 0;
        list-style: none;
    }

    [part="list-item"] {
        --ak-c-tree-view__node--PaddingLeft: calc(
            var(--ak-c-tree-view__node--nested-indent--base) *
                var(--ak-c-tree-view__node--depth, 0) + var(--ak-c-tree-view__node--indent--base)
        );
        --ak-c-tree-view__guide--Left: calc(
            var(--ak-c-tree-view__node--nested-indent--base) *
                var(--ak-c-tree-view__node--depth, 0) -
                var(--ak-c-tree-view__node-toggle-icon--MinWidth) / 2
        );
        position: relative;
    }

    [part="content"] {
        display: flex;
        align-items: center;
    }

    [part="content"]:hover,
    [part="content"]:focus-within {
        background-color: var(--ak-c-tree-view__node--hover--BackgroundColor);
    }

    [part="node"] {
        position: relative;
        display: flex;
        flex: 1 1;
        align-items: flex-start;
        min-width: 0;
        padding: var(--ak-c-tree-view__node--PaddingTop) var(--ak-c-tree-view__node--PaddingRight)
            var(--ak-c-tree-view__node--PaddingBottom) var(--ak-c-tree-view__node--PaddingLeft);
        color: var(--ak-c-tree-view__node--Color);
        text-align: left;
        cursor: pointer;
        border: 0;
    }

    [part="node"]:focus {
        background-color: var(--ak-c-tree-view__node--focus--BackgroundColor);
    }

    [aria-selected="true"] > [part="content"] > [part="node"] {
        color: var(--ak-c-tree-view__node--m-current--Color);
        font-weight: var(--ak-c-tree-view__node--m-current--FontWeight);
    }

    [part="node-container"] {
        display: contents;
    }

    [part="node-toggle"] {
        background-color: var(--ak-c-tree-view__node-toggle--BackgroundColor);
        position: absolute;
        top: var(--ak-c-tree-view__node--PaddingTop);
        left: var(--ak-c-tree-view__node--PaddingLeft);
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: var(--ak-c-tree-view__node-toggle--PaddingBlock)
            var(--ak-c-tree-view__node-toggle--PaddingInline);
        margin: 0;
        margin-block: calc(var(--ak-c-tree-view__node-toggle--PaddingBlock) * -1);
        font-family: inherit;
        font-size: 100%;
        color: var(--ak-c-tree-view__node-toggle--Color);
        border: 0;
        cursor: pointer;
        transform: translateX(-100%);
    }

    [aria-expanded="true"] > [part="content"] [part="node-toggle"] {
        color: var(--ak-c-tree-view__node-toggle--m-expanded--Color);
    }

    [part="node"]:hover [part="node-toggle"],
    [part="node"]:focus [part="node-toggle"],
    [part="node"]:active [part="node-toggle"] {
        color: var(--ak-c-tree-view__node-toggle--hover--Color);
    }

    [part="node-toggle-icon"] {
        display: inline-block;
        min-width: var(--ak-c-tree-view__node-toggle-icon--MinWidth);
        text-align: center;
        transition: var(--ak-c-tree-view__node-toggle-icon--Transition);
    }

    [aria-expanded="true"] > [part="content"] [part="node-toggle-icon"] {
        transform: rotate(var(--ak-c-tree-view__node-toggle-icon--m-expanded--Rotate));
    }

    [part="node-icon"] {
        padding-right: var(--ak-c-tree-view__node-icon--PaddingRight);
        color: var(--ak-c-tree-view__node-icon--Color);
    }

    [part="node-text"] {
        background-color: var(--ak-c-tree-view__node-text--BackgroundColor);
        padding: 0;
        margin: 0;
        font-family: inherit;
        font-size: 100%;
        line-height: inherit;
        font-weight: inherit;
        color: inherit;
        text-align: left;
        border: 0;
        cursor: pointer;
    }

    /* Guides: every nested item draws a vertical line down from its parent's toggle, and a
     * horizontal connector to its own node. The last sibling's line stops at its connector. */

    [part="list-item"] [part="list-item"]::before,
    [part="list-item"] [part="list-item"] > [part="content"] > [part="node"]::before {
        content: "";
        position: absolute;
        left: var(--ak-c-tree-view__guide--Left);
        background-color: var(--ak-c-tree-view__guide--Color);
    }

    [part="list-item"] [part="list-item"]::before {
        top: 0;
        z-index: var(--ak-c-tree-view__guide--ZIndex);
        width: var(--ak-c-tree-view__guide--Width);
        height: 100%;
    }

    [part="list-item"] ak-treeview-node:last-child > [part="list-item"]::before {
        height: var(--ak-c-tree-view__guide--node--Top);
    }

    [part="list-item"] [part="list-item"] > [part="content"] > [part="node"]::before {
        top: var(--ak-c-tree-view__guide--node--Top);
        width: var(--ak-c-tree-view__guide--node--Width);
        height: var(--ak-c-tree-view__guide--Width);
    }
`;

export default styles;
