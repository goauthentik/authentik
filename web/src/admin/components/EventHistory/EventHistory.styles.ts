import { css } from "lit";

export const styles = css`
    :host {
        display: grid;
        grid-template-columns: minmax(0, 1fr);
        row-gap: var(--ak-c-event-history--RowGap);
    }

    :host([hidden]) {
        display: none;
    }

    [part="toolbar"] {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: var(--ak-c-event-history__toolbar--Gap);
    }

    /* The toggle group doesn't wrap, so let it scroll on narrow screens. */
    [part="categories"] {
        max-width: 100%;
        overflow-x: auto;
        white-space: nowrap;
    }

    [part="older"] {
        justify-self: start;
    }
`;

export default styles;
