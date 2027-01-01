/**
 * @file ShadowDOM CSS for the Bookmark component
 */

import { css } from "lit";

export const styles = css`
    :host {
        display: inline-block;
    }

    :host([state="marked"]) {
        --ak-c-bookmark--Color: var(--ak-c-bookmark--m-marked--Color);
    }

    :host(:hover) {
        --ak-c-bookmark--Color: var(--ak-c-bookmark--hover--Color);
    }

    [part="bookmark"] {
        display: inline-block;
        padding-inline-start: var(--ak-c-bookmark--PaddingLeft);
        transform: translateY(var(--ak-c-bookmark--TranslateY));
    }

    [part="bookmark"] svg {
        height: var(--ak-c-bookmark--Height);
        width: fit-content;
        transition: var(--ak-c-bookmark--TransitionDuration);
    }

    [part="bookmark"] svg path {
        stroke: var(--ak-c-bookmark--Color);
        fill: var(--ak-c-bookmark--Color);
    }

    :host(:hover) [part="bookmark"] svg {
        scale: var(--ak-c-bookmark--hover--Scale);
    }
`;

export default styles;
