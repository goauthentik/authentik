import { css } from "lit";

export const styles = css`
    :host {
        display: block;
        color: var(--ak-c-timeline--Color);
        font-size: var(--ak-c-timeline--FontSize);
        line-height: var(--ak-c-timeline--LineHeight);
    }

    :host([hidden]) {
        display: none;
    }

    [part="day"] + [part="day"] {
        margin-block-start: var(--ak-c-timeline--RowGap);
    }

    [part="day-label"] {
        margin-block-end: var(--ak-c-timeline__day-label--MarginBottom);
        color: var(--ak-c-timeline__day-label--Color);
        font-family: var(--ak-c-timeline__day-label--FontFamily);
        font-weight: var(--ak-c-timeline__day-label--FontWeight);
    }

    [part="events"] {
        margin: 0;
        padding: 0;
        list-style: 0;
    }

    [part="event"] {
        position: relative;
        display: grid;
        grid-template-columns:
            auto var(--ak-c-timeline__time--MinWidth) var(--ak-c-timeline__marker--Size)
            minmax(0, 1fr);
        column-gap: var(--ak-c-timeline__event--ColumnGap);
        padding-block: var(--ak-c-timeline__event--PaddingBlock);
    }

    .no-expansion [part="event"] {
        grid-template-columns:
            var(--ak-c-timeline__time--MinWidth) var(--ak-c-timeline__marker--Size)
            minmax(0, 1fr);
    }

    [part="toggle"] {
        --ak-c-expansion-toggle--PaddingTop: 0;
        --ak-c-expansion-toggle--PaddingRight: 0;
        --ak-c-expansion-toggle--PaddingBottom: 0;
    }

    [part="time"] {
        color: var(--ak-c-timeline__time--Color);
        font-variant-numeric: tabular-nums;
        text-align: end;
        white-space: nowrap;
    }

    [part~="marker"] {
        width: var(--ak-c-timeline__marker--Size);
        height: var(--ak-c-timeline__marker--Size);
        margin-block-start: calc((1lh - var(--ak-c-timeline__marker--Size)) / 2);
        border-radius: 50%;
        background-color: var(--ak-c-timeline__marker--Color);
    }

    [part~="marker"][part~="warning"] {
        --ak-c-timeline__marker--Color: var(--ak-c-timeline__marker--m_warning--Color);
    }

    [part~="marker"][part~="danger"] {
        --ak-c-timeline__marker--Color: var(--ak-c-timeline__marker--m_danger--Color);
    }

    [part="details"] {
        grid-column: 4;
        mid-width: 4;
        overflow-x: auto;
        padding-block-start: var(--ak-c-timeline__event--PaddingBlock);
    }
`;

export default styles;
