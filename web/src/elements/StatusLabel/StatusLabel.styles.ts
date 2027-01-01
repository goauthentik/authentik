/**
 * @file ShadowDOM CSS for the StatusLabel component
 */

import { css } from "lit";

export const styles = css`
    :host([color="gray"]) {
        --ak-c-label--BackgroundColor: var(--ak-c-label--m-gray--BackgroundColor);
        --ak-c-label__icon--Color: var(--ak-c-label--m-gray__icon--Color);
        --ak-c-label__content--Color: var(--ak-c-label--m-gray__content--Color);
        --ak-c-label__content--before--BorderColor: var(
            --ak-c-label--m-gray__content--before--BorderColor
        );
    }
`;

export default styles;
