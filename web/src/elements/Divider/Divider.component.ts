/**
 * @file Implementation code for the Divider component
 */

import styles from "./Divider.styles";

import { classList } from "#elements/directives/class-list";

import { html, LitElement } from "lit";
import { property, state } from "lit/decorators.js";

export const dividerVariant = ["default", "strong", "subtle"] as const;

export type DividerVariant = (typeof dividerVariant)[number];

export const dividerOrientation = ["horizontal", "vertical"] as const;

export type DividerOrientation = (typeof dividerOrientation)[number];

/**
 * @element ak-divider
 * @summary A visual divider that creates thematic breaks or separation between content sections
 *
 * @attr {string} variant - Visual style variant: "default", "strong", "subtle"
 * @attr {string} orientation - Layout orientation: "horizontal", "vertical"
 *
 * @slot - Optional content to display in the middle of the divider line
 *
 * @csspart divider - The main container element for the divider
 * @csspart line - The line elements (before and after content if content exists)
 * @csspart start - The line element before content (when content is present)
 * @csspart end - The line element after content (when content is present)
 * @csspart content - The wrapper around the slotted content
 *
 * See the `Divider.root.css` file in this folder for the CSS Custom Properties that
 * control the appearance of this component.
 */

export class Divider extends LitElement {
    static readonly styles = [styles];

    // CSS-only: declared so that tooling can type-check the attribute.
    @property({ reflect: true })
    public variant?: DividerVariant;

    // CSS-only: declared so that tooling can type-check the attribute.
    @property({ reflect: true })
    public orientation?: DividerOrientation;

    @state()
    private hasContent = false;

    private onSlotChange = (ev: Event) => {
        const nodes = (ev.target as HTMLSlotElement).assignedNodes({ flatten: true });

        this.hasContent = nodes.some(
            (n) =>
                n.nodeType === Node.ELEMENT_NODE ||
                (n.nodeType === Node.TEXT_NODE && (n.textContent ?? "").trim().length > 0),
        );
    };

    render() {
        const contentClass = classList([this.hasContent && "has-content"]);

        return html`<div part="divider">
            <span part="line start"></span>
            <span part="content" class=${contentClass}
                ><slot @slotchange=${this.onSlotChange}></slot
            ></span>
            <span part="line end"></span>
        </div> `;
    }

    updated() {
        if (this.hasContent) {
            this.removeAttribute("role");
        } else {
            this.setAttribute("role", "separator");
        }
    }
}
