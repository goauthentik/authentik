import { type TreeView } from "./TreeView.component";
import { type TreeViewItem } from "./types";

import { EVENT_REFRESH } from "#common/constants";

import { AKElement } from "#elements/Base";
import { updateSearchParams } from "#elements/router/core/search-params";
import { SlottedTemplateResult } from "#elements/types";
import { ifPresent } from "#elements/utils/attributes";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { property } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";

/**
 * @element ak-treeview-node
 * @summary One node of an `ak-treeview`. Internal: rendered only by `ak-treeview`.
 *
 * Renders into its own light DOM so that, nested inside the tree's shadow root, it is styled by
 * the tree's stylesheet and its parts are exposed as the tree's parts.
 */
export class TreeViewNode extends AKElement {
    @property({ attribute: false })
    public item: TreeViewItem | null = null;

    @property({ type: Boolean })
    public open = false;

    @property({ attribute: false })
    public host: TreeView | null = null;

    @property({ type: String, attribute: "active-path" })
    public activePath = "";

    @property({ type: String })
    public separator = "";

    public get openable(): boolean {
        return (this.item?.childItems || []).length > 0;
    }

    public get fullPath(): string {
        const pathItems = [];
        let item = this.item;

        while (item) {
            if (item.id) {
                pathItems.push(item.id);
            }

            item = item.parent || null;
        }

        return pathItems.reverse().join(this.separator);
    }

    protected createRenderRoot() {
        return this;
    }

    protected override firstUpdated(): void {
        const pathSegments = this.activePath.split(this.separator);
        const level = this.item?.level || 0;
        // Ignore the last item as that shouldn't be expanded
        pathSegments.pop();

        if (pathSegments[level] === this.item?.id) {
            this.open = true;
        }

        if (this.activePath === this.fullPath && this.host) {
            this.host.activeNode = this;
        }
    }

    #selectionListener = () => {
        if (this.host) {
            this.host.activeNode = this;
        }

        updateSearchParams({ path: this.fullPath });

        this.dispatchEvent(
            new CustomEvent(EVENT_REFRESH, {
                bubbles: true,
                composed: true,
                detail: {
                    path: this.fullPath,
                },
            }),
        );
    };

    protected override render(): SlottedTemplateResult {
        const shouldRenderChildren = (this.item?.childItems || []).length > 0 && this.open;
        const itemLabel = this.item?.label || msg("Unnamed");
        const current = this.host?.activeNode === this;

        return html`<li
            part="list-item"
            style=${styleMap({ "--ak-c-tree-view__node--depth": String((this.item?.level ?? -1) + 1) })}
            role="treeitem"
            aria-expanded=${ifPresent(this.openable, this.open ? "true" : "false")}
            aria-label=${itemLabel}
            aria-selected=${current ? "true" : "false"}
            tabindex="0"
        >
            <div part="content">
                <div part="node" @click=${this.#selectionListener}>
                    <div part="node-container">
                        ${
                            this.openable
                                ? html` <button
                                      type="button"
                                      part="node-toggle"
                                      aria-label=${ifPresent(
                                          this.openable,
                                          this.open
                                              ? msg(str`Collapse "${itemLabel}"`)
                                              : msg(str`Expand "${itemLabel}"`),
                                      )}
                                      @click=${(e: Event) => {
                                          if (this.openable) {
                                              this.open = !this.open;
                                              e.stopPropagation();
                                          }
                                      }}
                                  >
                                      <span part="node-toggle-icon">
                                          <i class="fas fa-angle-right" aria-hidden="true"></i>
                                      </span>
                                  </button>`
                                : null
                        }
                        <span part="node-icon">
                            <i
                                class="fas ${this.open ? "fa-folder-open" : "fa-folder"}"
                                aria-hidden="true"
                            ></i>
                        </span>
                        <button
                            type="button"
                            part="node-text"
                            aria-label=${msg(str`Select "${itemLabel}"`)}
                            @click=${this.#selectionListener}
                        >
                            ${itemLabel}
                        </button>
                    </div>
                </div>
            </div>
            <ul
                part="list"
                ?hidden=${!shouldRenderChildren}
                role="group"
                aria-label=${msg(str`Items of "${itemLabel}"`)}
            >
                ${this.item?.childItems.map((item) => {
                    return html`<ak-treeview-node
                        .item=${item}
                        active-path=${this.activePath}
                        separator=${this.separator}
                        .host=${this.host}
                    ></ak-treeview-node>`;
                })}
            </ul>
        </li> `;
    }
}

//#endregion

//#region Tree View
