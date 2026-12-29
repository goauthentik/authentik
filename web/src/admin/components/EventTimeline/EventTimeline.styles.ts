import { css } from "lit";

export const styles = css`
    :host {
        display: block;
        color: var(--ak-c-event-timeline--Color);
        font-size: var(--ak-c-event-timeline--FontSize);
        line-height: var(--ak-c-event-timeline--LineHeight);
    }

    :host([hidden]) {
        display: none;
    }

    [part="day"] + [part="day"] {
        margin-block-start: var(--ak-c-event-timeline--RowGap);
    }

    [part="day-label"] {
        margin-block-end: var(--ak-c-event-timeline__day-label--MarginBottom);
        color: var(--ak-c-event-timeline__day-label--Color);
        font-family: var(--ak-c-event-timeline__day-label--FontFamily);
        font-size: var(--ak-c-event-timeline__day-label--FontSize);
        font-weight: var(--ak-c-event-timeline__day-label--FontWeight);
    }

    [part="events"] {
        margin: 0;
        padding: 0;
        list-style: none;
    }

    [part="event"] {
        position: relative;
        display: grid;
        grid-template-columns:
            auto var(--ak-c-event-timeline__time--MinWidth) var(--ak-c-event-timeline__marker--Size)
            minmax(0, 1fr);
        column-gap: var(--ak-c-event-timeline__event--ColumnGap);
        padding-block: var(--ak-c-event-timeline__event--PaddingBlock);
    }

    [part="toggle"] {
        --ak-c-expansion-toggle--PaddingTop: 0;
        --ak-c-expansion-toggle--PaddingRight: 0;
        --ak-c-expansion-toggle--PaddingBottom: 0;
        /* The toggle's icon has no fill of its own, so it would stay black in dark mode. */
        fill: currentColor;
    }

    [part="time"] {
        color: var(--ak-c-event-timeline__time--Color);
        font-variant-numeric: tabular-nums;
        text-align: end;
        white-space: nowrap;
    }

    [part~="marker"] {
        width: var(--ak-c-event-timeline__marker--Size);
        height: var(--ak-c-event-timeline__marker--Size);
        margin-block-start: calc((1lh - var(--ak-c-event-timeline__marker--Size)) / 2);
        border-radius: 50%;
        background-color: var(--ak-c-event-timeline__marker--Color);
    }

    [part~="marker"][part~="warning"] {
        --ak-c-event-timeline__marker--Color: var(--ak-c-event-timeline__marker--m-warning--Color);
    }

    [part~="marker"][part~="danger"] {
        --ak-c-event-timeline__marker--Color: var(--ak-c-event-timeline__marker--m-danger--Color);
    }

    [part="summary"] {
        overflow-wrap: anywhere;
    }

    /* renderEventUser() stacks its lines for a table cell; here they are part of a sentence. */
    [part="actor"] > * {
        display: inline;
    }

    [part="target"] {
        font-weight: var(--ak-c-event-timeline__target--FontWeight);
    }

    [part="actor"] small,
    [part="client-ip"],
    [part="message"] {
        color: var(--ak-c-event-timeline__meta--Color);
    }

    /* Exceptions put a whole traceback in the message. The details show all of it. */
    [part="message"] {
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    [part="details"] {
        grid-column: 4;
        min-width: 0;
        overflow-x: auto;
        padding-block-start: var(--ak-c-event-timeline__event--PaddingBlock);
    }
`;

export default styles;
