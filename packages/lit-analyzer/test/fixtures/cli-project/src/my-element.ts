declare function html(strings: TemplateStringsArray, ...values: unknown[]): unknown;

export class MyElement extends HTMLElement {
    public render(): unknown {
        return html`<input maxlength="${{} as number | undefined}" my-global-attribute />`;
    }
}

customElements.define("my-element", MyElement);

declare global {
    interface HTMLElementTagNameMap {
        "my-element": MyElement;
    }
}
