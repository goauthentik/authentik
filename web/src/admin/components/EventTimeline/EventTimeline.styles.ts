import { css } from "lit";

export const styles = css`
    /* The rows share these columns, so the time column is as wide as the widest time shown. */
    :host {
        display: grid;
        grid-template-columns: auto auto auto minmax(0, 1fr);
        column-gap: var(--ak-c-event-timeline__event--ColumnGap);
        color: var(--ak-c-event-timeline--Color);
        font-size: var(--ak-c-event-timeline--FontSize);
        line-height: var(--ak-c-event-timeline--LineHeight);
    }

    :host([no-expansion]) {
        grid-template-columns: auto auto minmax(0, 1fr);
    }

    :host([hidden]) {
        display: none;
    }

    a {
        color: var(--ak-c-event-timeline__link--Color);
        text-decoration: var(--ak-c-event-timeline__link--TextDecoration);
    }

    a:hover,
    a:focus-visible {
        color: var(--ak-c-event-timeline__link--hover--Color);
        text-decoration: var(--ak-c-event-timeline__link--hover--TextDecoration);
    }

    ak-empty-state,
    [part="day-label"] {
        grid-column: 1 / -1;
        margin-top: 0;
    }

    [part="day"],
    [part="events"],
    [part="event"] {
        display: grid;
        grid-column: 1 / -1;
        grid-template-columns: subgrid;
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
        padding-block: var(--ak-c-event-timeline__event--PaddingBlock);
    }

    :host([compact]) [part="day"] {
        margin-block-start: var(--ak-c-event-timeline--m-compact--RowGap);
    }

    :host([compact]) [part="event"] {
        padding-block: calc(var(--ak-c-event-timeline__event--PaddingBlock) / 2);
    }

    /* Narrow + compact is unreadable; use a different spacing when narrow is active */
    :host([narrow][compact]) [part="event"] {
        padding-block: calc(var(--ak-c-event-timeline__event--PaddingBlock) / 1.75);
    }

    [part="entry"] {
        display: contents;
        text-wrap: pretty;
    }

    [part="toggle"] {
        --ak-c-expansion-toggle--PaddingTop: 0;
        --ak-c-expansion-toggle--PaddingRight: 0;
        --ak-c-expansion-toggle--PaddingBottom: 0;
        /* The toggle's icon has no fill of its own, so it would stay black in dark mode. */
        fill: currentColor;
    }

    [part="time"] {
        display: inline-block;
        color: var(--ak-c-event-timeline__time--Color);
        /* The next three guarantee that the ':' in the time are in-line, to give the impression of a column */
        width: 8ch; /* 00:00 PM */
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
        min-width: 0;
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
        grid-column: 2 / -1;
        min-width: 0;
        padding-block: var(--ak-c-event-timeline__event--PaddingBlock);
    }

    /* Unlike an expanded table row, the timeline has no tint behind the card to set it apart. */
    ak-section-card::part(card) {
        border: var(--ak-c-event-timeline__details--BorderWidth) solid
            var(--ak-c-event-timeline__details--BorderColor);
    }

    /* Scroll inside the card; scrolling its container would clip the shadow. */
    ak-event-info {
        display: block;
        overflow-x: auto;
    }

    :host([narrow]) [part="entry"] {
        display: block;
        grid-column: 2 / -1;
    }

    :host([narrow][no-expansion]) [part="entry"] {
        grid-column: 1 / -1;
        padding-inline-start: var(--ak-c-event-timeline__entry--m-no-expansion-PaddingInlineStart);
        text-indent: calc(
            var(--ak-c-event-timeline__entry--m-no-expansion-PaddingInlineStart) * -1
        );
    }

    :host([narrow][no-expansion]) [part="event"] {
        grid-column: 1 / -1;
        padding-inline-start: var(--ak-c-event-timeline__event--m-no-expansion-PaddingInlineStart);
    }

    :host([narrow]) [part~="marker"] {
        display: inline-block;
        margin-block-start: 0;
        margin-inline: calc(var(--ak-c-event-timeline__event--ColumnGap) / 2);
        vertical-align: middle;
    }

    :host([narrow]) [part="summary"] {
        display: inline;
    }

    :host([narrow]) [part="message"] {
        display: inline;
        padding-inline-start: 0.25em;
        white-space: normal;
    }

    :host([narrow]) [part="message"]::before {
        content: "·";
        position: relative;
        left: -0.25em;
    }
`;

export default styles;
