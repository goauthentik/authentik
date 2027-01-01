import { css } from "lit";

export const styles = css`
    :host {
        display: inline-block;
        height: var(--ak-c-spark-bar--Height);
        max-width: 100%;
    }

    :host([size="inline"]) {
        --ak-c-spark-bar--Height: var(--ak-c-spark-bar--m-inline--Height);
        margin-block-start: calc(var(--ak-c-spark-bar--Height) / -4);
    }

    :host([size="sm"]) {
        --ak-c-spark-bar--Height: var(--ak-c-spark-bar--m-sm--Height);
    }

    :host([size="lg"]) {
        --ak-c-spark-bar--Height: var(--ak-c-spark-bar--m-lg--Height);
    }

    :host([size="fill"]) {
        --ak-c-spark-bar--Height: var(--ak-c-spark-bar--m-fill--Height);

        display: block;
        width: 100%;
    }

    :host([color="green"]) {
        --ak-c-spark-bar__bar--BackgroundColor: var(
            --ak-c-spark-bar--m-green__bar--BackgroundColor
        );
    }

    :host([color="cyan"]) {
        --ak-c-spark-bar__bar--BackgroundColor: var(--ak-c-spark-bar--m-cyan__bar--BackgroundColor);
    }

    :host([color="gold"]) {
        --ak-c-spark-bar__bar--BackgroundColor: var(--ak-c-spark-bar--m-gold__bar--BackgroundColor);
    }

    :host([color="orange"]) {
        --ak-c-spark-bar__bar--BackgroundColor: var(
            --ak-c-spark-bar--m-orange__bar--BackgroundColor
        );
    }

    :host([color="red"]) {
        --ak-c-spark-bar__bar--BackgroundColor: var(--ak-c-spark-bar--m-red__bar--BackgroundColor);
    }

    :host([hidden]) {
        display: none;
    }

    [part="chart"] {
        position: relative;
        display: flex;
        align-items: flex-end;
        gap: var(--ak-c-spark-bar--Gap);
        height: 100%;
    }

    [part="bar"] {
        flex: 1 1 auto;
        width: calc(var(--ak-c-spark-bar--Height) / 5.9);
        min-width: 0;
        min-height: var(--ak-c-spark-bar__bar--MinHeight);
        background-color: var(--ak-c-spark-bar__bar--BackgroundColor);
        border-top-left-radius: var(--ak-c-spark-bar__bar--BorderRadius);
        border-top-right-radius: var(--ak-c-spark-bar__bar--BorderRadius);
    }

    :host([size="fill"]) [part="bar"] {
        width: auto;
    }

    /* The bars are filled with background-color. forced-colors removes backgrounds,
     * so this puts the colors back */
    @media (forced-colors: active) {
        [part="bar"] {
            background-color: CanvasText;
        }
    }
`;

export default styles;
