/**
 * @file ShadowDOM CSS for the Alert component
 */

import { css } from "lit";

export const styles = css`
    :host {
        display: block;
    }

    :host([level="success"]) {
        --ak-c-alert--BorderTopColor: var(--ak-c-alert--m-success--BorderTopColor);
        --ak-c-alert__icon--Color: var(--ak-c-alert--m-success__icon--Color);
        --ak-c-alert__title--Color: var(--ak-c-alert--m-success__title--Color);
        --ak-c-alert--m-inline--BackgroundColor: var(
            --ak-c-alert--m-inline--m-success--BackgroundColor
        );
    }

    :host([level="danger"]) {
        --ak-c-alert--BorderTopColor: var(--ak-c-alert--m-danger--BorderTopColor);
        --ak-c-alert__icon--Color: var(--ak-c-alert--m-danger__icon--Color);
        --ak-c-alert__title--Color: var(--ak-c-alert--m-danger__title--Color);
        --ak-c-alert--m-inline--BackgroundColor: var(
            --ak-c-alert--m-inline--m-danger--BackgroundColor
        );
    }

    :host([level="warning"]) {
        --ak-c-alert--BorderTopColor: var(--ak-c-alert--m-warning--BorderTopColor);
        --ak-c-alert__icon--Color: var(--ak-c-alert--m-warning__icon--Color);
        --ak-c-alert__title--Color: var(--ak-c-alert--m-warning__title--Color);
        --ak-c-alert--m-inline--BackgroundColor: var(
            --ak-c-alert--m-inline--m-warning--BackgroundColor
        );
    }

    :host([level="info"]) {
        --ak-c-alert--BorderTopColor: var(--ak-c-alert--m-info--BorderTopColor);
        --ak-c-alert__icon--Color: var(--ak-c-alert--m-info__icon--Color);
        --ak-c-alert__title--Color: var(--ak-c-alert--m-info__title--Color);
        --ak-c-alert--m-inline--BackgroundColor: var(
            --ak-c-alert--m-inline--m-info--BackgroundColor
        );
    }

    :host([inline]) {
        --ak-c-alert--BoxShadow: var(--ak-c-alert--m-inline--BoxShadow);
        --ak-c-alert--BackgroundColor: var(--ak-c-alert--m-inline--BackgroundColor);
    }

    :host([plain]) {
        --ak-c-alert--BorderTopWidth: var(--ak-c-alert--m-plain--BorderTopWidth);
        --ak-c-alert--BackgroundColor: var(--ak-c-alert--m-plain--BackgroundColor);
        --ak-c-alert--PaddingTop: var(--ak-c-alert--m-plain--PaddingTop);
        --ak-c-alert--PaddingRight: var(--ak-c-alert--m-plain--PaddingRight);
        --ak-c-alert--PaddingBottom: var(--ak-c-alert--m-plain--PaddingBottom);
        --ak-c-alert--PaddingLeft: var(--ak-c-alert--m-plain--PaddingLeft);
    }

    [part="container"] {
        position: relative;
        display: grid;
        grid-template-columns: max-content 1fr;
        grid-template-areas: "icon title";
        padding: var(--ak-c-alert--PaddingTop) var(--ak-c-alert--PaddingRight)
            var(--ak-c-alert--PaddingBottom) var(--ak-c-alert--PaddingLeft);
        font-size: var(--ak-c-alert--FontSize);
        color: var(--ak-c-alert--Color);
        background-color: var(--ak-c-alert--BackgroundColor);
        border-top: var(--ak-c-alert--BorderTopWidth) solid var(--ak-c-alert--BorderTopColor);
        box-shadow: var(--ak-c-alert--BoxShadow);
    }

    [part="icon"] {
        grid-area: icon;
        display: flex;
        margin-top: var(--ak-c-alert__icon--MarginTop);
        margin-right: var(--ak-c-alert__icon--MarginRight);
        font-size: var(--ak-c-alert__icon--FontSize);
        color: var(--ak-c-alert__icon--Color);
    }

    [part="title"] {
        grid-area: title;
        font-weight: var(--ak-c-alert__title--FontWeight);
        color: var(--ak-c-alert__title--Color);
        word-break: break-word;
    }
`;

export default styles;
