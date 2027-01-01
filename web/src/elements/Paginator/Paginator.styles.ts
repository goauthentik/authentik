import { css } from "lit";

export const styles = css`
    *,
    *::before,
    *::after {
        box-sizing: border-box;
    }

    :host {
        display: inline-block;
        padding-inline-start: var(--ak-c-pagination--PaddingLeft);
        padding-inline-end: var(--ak-c-pagination--PaddingRight);
        --ak-c-pagination__total-items--Display: none;
        --ak-c-pagination__total-items--Visibility: hidden;
    }

    :host([compact]) {
        --ak-c-pagination--Gap: var(--ak-c-pagination--m-compact--Gap);
        --ak-c-pagination--nav-buttons--Gap: var(--ak-c-pagination--m-compact--nav-buttons--Gap);
    }

    [part="pagination"] {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: var(--ak-c-pagination--JustifyContent);
        min-width: var(--ak-c-pagination--MinWidth);
        gap: var(--ak-c-pagination--Gap);
        font-size: var(--ak-c-pagination--FontSize);
    }

    [part="pagination-nav"] {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: var(--ak-c-pagination--nav-buttons--Gap);
    }

    [part~="paginator-button"] {
        border: none;
        margin: 0;
        font-family: inherit;
        font-size: 100%;
        line-height: var(--pf-global--LineHeight--md);
        color: var(--ak-c-pagination--indicator--Color);
        background-color: inherit;
        padding-inline-start: 0;
        padding-inline-end: 0;
        cursor: pointer;
    }

    [part~="paginator-button"]:hover {
        border: none;
        --ak-c-pagination--indicator--Color: var(--ak-c-pagination--indicator--hover--Color);
    }

    [part~="paginator-button"]:focus {
        border: none;
        --ak-c-pagination--indicator--Color: var(--ak-c-pagination--indicator--focus--Color);
    }

    [part~="paginator-button"]:active {
        border: none;
        --ak-c-pagination--indicator--Color: var(--ak-c-pagination--indicator--active--Color);
    }

    [part~="paginator-button"]:disabled {
        border: none;
        cursor: default;
        --ak-c-pagination--indicator--Color: var(--ak-c-pagination--indicator--disabled--Color);
    }

    [part="page-select"],
    [part="page-select"] > * {
        white-space: nowrap;
    }

    [part="total-count"] {
        display: var(--ak-c-pagination__total-items--Display);
        visibility: var(--ak-c-pagination__total-items--Visibility);
        color: var(--ak-c-pagination--total-count--Color);
    }

    [part="total-count"] b {
        font-weight: 500;
    }

    [part="page-select-control"] {
        width: calc(var(--ak-c-pagination__page-select--form-control--width) + 2em);
        margin: 0;
        font-family: inherit;
        font-size: 100%;
        line-height: var(--pf-global--LineHeight--md);
        color: var(--pf-global--Color--100);
    }

    :host([disabled]) {
        opacity: 0.5;
    }

    /* Yes, EM. It's about the size-as-displayed */
    @media (min-width: 40em) {
        [part="total-count"] {
            --ak-c-pagination__total-items--Display: inline-block;
            --ak-c-pagination__total-items--Visibility: visible;
        }
        [part="pagination"] {
            --ak-c-pagination--MinWidth: var(--ak-c-pagination--full--MinWidth);
        }
    }
`;

export default styles;
