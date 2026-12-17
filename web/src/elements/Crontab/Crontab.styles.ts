/**
 * @file ShadowDOM CSS for the Crontab component
 */

import { css } from "lit";

export const styles = css`
    :host {
        background-color: var(--ak-crontab--BackgroundColor);
        word-break: var(--ak-crontab--WordBreak);
        text-wrap: balance;
        display: inline-flex;
        flex-direction: var(--ak-crontab--Direction);
        gap: var(--ak-crontab--Gap);
    }

    [part="description"] {
        font-size: var(--ak-crontab--description--FontSize);
        font-style: var(--ak-crontab--description--FontStyle);
        color: var(--ak-crontab--description--Color);
        max-width: var(--ak-crontab--description--MaxWidth);
    }

    [part="value"] {
        font-size: var(--ak-crontab--value--FontSize);
        font-style: var(--ak-crontab--value--FontStyle);
        color: var(--ak-crontab--value--Color);
    }
`;

export default styles;
