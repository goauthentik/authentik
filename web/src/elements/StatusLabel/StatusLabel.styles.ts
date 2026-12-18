/**
 * @file ShadowDOM CSS for the StatusLabel component
 */

import { css } from "lit";

export const styles = css`
    :host([color="gray"]) {
        --ak-c-label--BackgroundColor: var(--pf-global--palette--black-100);
        --ak-c-label__icon--Color: var(--pf-global--primary-color--100);
        --ak-c-label__content--Color: var(--pf-global--info-color--200);
        --ak-c-label__content--before--BorderColor: var(--pf-global--palette--black-400);
    }
`;

export default styles;
