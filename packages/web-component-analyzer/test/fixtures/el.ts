import { LitElement, html } from "lit";
import { customElement, property } from "lit/decorators.js";
@customElement("my-el")
export class MyEl extends LitElement {
    @property({ type: Number }) count = 0;
    @property() label?: string;
    render() {
        return html`<my-el .count=${"nope"} label=${this.label}></my-el>`;
    }
}
declare global {
    interface HTMLElementTagNameMap {
        "my-el": MyEl;
    }
}
