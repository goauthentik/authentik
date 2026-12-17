import "#elements/ak-expansion-toggle";
import Styles from "./Expand.styles";

import { ExpansionToggle } from "#elements/ak-expansion-toggle";
import { AKElement } from "#elements/Base";

import { msg } from "@lit/localize";
import { html } from "lit";
import { property, query } from "lit/decorators.js";

export class Expand extends AKElement {
    @property({ type: Boolean, reflect: true })
    public expanded = false;

    @property({ type: String, attribute: "text-open" })
    public textOpen = msg("Show less");

    @property({ type: String, attribute: "text-closed" })
    public textClosed = msg("Show more");

    static styles = [Styles];

    @query("ak-expansion-toggle")
    toggle!: ExpansionToggle;

    @query('[part="content"]')
    content!: HTMLDivElement;

    onToggle(ev: ToggleEvent) {
        this.expanded = ev.newState === "open";
    }

    render() {
        return html` <ak-expansion-toggle
                part="toggle"
                @toggle=${this.onToggle}
                ?expanded=${this.expanded}
                ><span part="toggle-text" slot="label"
                    >${this.expanded ? this.textOpen : this.textClosed}</span
                ></ak-expansion-toggle
            >
            <div part="content" ?hidden=${!this.expanded}>
                <slot></slot>
            </div>`;
    }

    protected override firstUpdated() {
        if (this.toggle && this.content) {
            this.toggle.controls = this.content;
        }
    }
}
