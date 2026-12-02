import { css } from "lit";

export const styles = css`
    :host {
        display: inline-block;
        vertical-align: 0;
    }

    :host([inline]) {
        vertical-align: -0.125em;
    }

    :host([hidden]) {
        display: none;
    }

    [part="icon"] {
        display: block;
    }

    svg:not([width]) {
        width: inherit;
    }

    svg:not([height]) {
        height: inherit;
    }

    .mask {
        background-color: currentColor;
        mask-image: var(--svg);
        mask-repeat: no-repeat;
        mask-size: 100% 100%;
    }

    .bg {
        background-color: transparent;
        background-image: var(--svg);
        background-repeat: no-repeat;
        background-size: 100% 100%;
    }
`;

//
export default styles;
