import { css } from "lit";

export const styles = css`
    :host {
        display: inline-block;
        vertical-align: var(--ak-c-icon--VerticalAlign, -0.125em);
        color: var(--ak-c-icon--Color);
        /* Fallbacks keep the icon at 1em where the root tokens aren't loaded. */
        height: var(--ak-c-icon--Height, 1em);
        width: var(--ak-c-icon--Width, 1em);
    }

    /* Explicit dimensions size the SVG itself; the host shrink-wraps it. */
    :host([width]),
    :host([height]) {
        width: auto;
        height: auto;
    }

    :host([hidden]) {
        display: none;
    }

    :host([variant="danger"]) {
        --ak-c-icon--Color: var(--ak-c-icon--m-danger--Color);
    }

    :host([variant="warning"]) {
        --ak-c-icon--Color: var(--ak-c-icon--m-warning--Color);
    }

    :host([variant="success"]) {
        --ak-c-icon--Color: var(--ak-c-icon--m-success--Color);
    }

    :host([variant="info"]) {
        --ak-c-icon--Color: var(--ak-c-icon--m-info--Color);
    }

    :host([size="sm"]) {
        --ak-c-icon--Width: var(--ak-c-icon--m-sm--Width);
        --ak-c-icon--Height: var(--ak-c-icon--m-sm--Height);
    }

    :host([size="md"]) {
        --ak-c-icon--Width: var(--ak-c-icon--m-md--Width);
        --ak-c-icon--Height: var(--ak-c-icon--m-md--Height);
    }

    :host([size="lg"]) {
        --ak-c-icon--Width: var(--ak-c-icon--m-lg--Width);
        --ak-c-icon--Height: var(--ak-c-icon--m-lg--Height);
    }

    :host([size="xl"]) {
        --ak-c-icon--Width: var(--ak-c-icon--m-xl--Width);
        --ak-c-icon--Height: var(--ak-c-icon--m-xl--Height);
    }

    [part="icon"] {
        display: block;
        overflow: visible;
        animation-name: var(--ak-c-icon--AnimationName, none);
        animation-delay: var(--ak-c-icon--AnimationDelay);
        animation-direction: var(--ak-c-icon--AnimationDirection);
        animation-duration: var(--ak-c-icon--AnimationDuration);
        animation-iteration-count: var(--ak-c-icon--AnimationIterationCount);
        animation-timing-function: var(--ak-c-icon--AnimationTimingFunction);
    }

    svg path,
    svg line,
    svg polyline,
    svg rect {
        stroke-linecap: round;
        stroke-linejoin: round;
    }

    svg {
        filter: blur(0.4px);
    }

    svg:not([width]) {
        width: inherit;
    }

    svg:not([height]) {
        height: inherit;
    }

    .mask {
        background-color: currentColor;
        mask-image: var(--svg);
        mask-repeat: no-repeat;
        mask-size: 100% 100%;
    }

    .bg {
        background-color: transparent;
        background-image: var(--svg);
        background-repeat: no-repeat;
        background-size: 100% 100%;
    }

    /* Forced colors replaces background-color, which would paint the mask in the canvas color. */
    @media (forced-colors: active) {
        .mask {
            forced-color-adjust: none;
            background-color: CanvasText;
        }
    }

    /* prettier-ignore */
    @keyframes ak-beat {
        0%, 90% { transform: scale(1); }
        45%     { transform: scale(var(--ak-c-icon--m-beat--Scale)); }
    }

    @keyframes ak-bounce {
        0% {
            transform: scale(1, 1) translateY(0);
        }

        10% {
            transform: scale(var(--ak-c-icon--m-bounce--StartScale)) translateY(0);
        }

        30% {
            transform: scale(var(--ak-c-icon--m-bounce--JumpScale))
                translateY(calc(-1 * var(--ak-c-icon--m-bounce--JumpHeight)));
        }

        50% {
            transform: scale(var(--ak-c-icon--m-bounce--LandScale)) translateY(0);
        }

        57% {
            transform: scale(1, 1) translateY(calc(-1 * var(--ak-c-icon--m-bounce--ReboundHeight)));
        }

        64%,
        100% {
            transform: scale(1, 1) translateY(0);
        }
    }

    /* prettier-ignore */
    @keyframes ak-fade {
        50% { opacity: var(--ak-c-icon--m-fade--Opacity); }
    }

    @keyframes ak-beat-fade {
        0%,
        100% {
            opacity: var(--ak-c-icon--m-beat-fade--Opacity);
            transform: scale(1);
        }

        50% {
            opacity: 1;
            transform: scale(var(--ak-c-icon--m-beat-fade--Scale));
        }
    }

    @keyframes ak-flip {
        50% {
            transform: rotate3d(var(--ak-c-icon--m-flip--Axis), var(--ak-c-icon--m-flip--Angle));
        }
    }

    @keyframes ak-flip-down {
        50% {
            transform: rotate3d(
                var(--ak-c-icon--m-flip-down--Axis),
                var(--ak-c-icon--m-flip-down--Angle)
            );
        }
    }

    /* prettier-ignore */
    @keyframes ak-shake {
        0%        { transform: rotate(-15deg); }
        4%        { transform: rotate(15deg); }
        8%, 24%   { transform: rotate(-18deg); }
        12%, 28%  { transform: rotate(18deg); }
        16%       { transform: rotate(-22deg); }
        20%       { transform: rotate(22deg); }
        32%       { transform: rotate(-12deg); }
        36%       { transform: rotate(12deg); }
        40%, 100% { transform: rotate(0deg); }
    }

    /* prettier-ignore */
    @keyframes ak-spin {
        0%   { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }

    :host([effect="beat"]) {
        --ak-c-icon--AnimationName: ak-beat;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-beat--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-beat--AnimationTimingFunction);
    }

    :host([effect="bounce"]) {
        --ak-c-icon--AnimationName: ak-bounce;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-bounce--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-bounce--AnimationTimingFunction);
    }

    :host([effect="fade"]) {
        --ak-c-icon--AnimationName: ak-fade;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-fade--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-fade--AnimationTimingFunction);
    }

    :host([effect="beat-fade"]) {
        --ak-c-icon--AnimationName: ak-beat-fade;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-beat-fade--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(
            --ak-c-icon--m-beat-fade--AnimationTimingFunction
        );
    }

    :host([effect="flip"]) {
        --ak-c-icon--AnimationName: ak-flip;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-flip--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-flip--AnimationTimingFunction);
    }

    :host([effect="flip-down"]) {
        --ak-c-icon--AnimationName: ak-flip-down;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-flip-down--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(
            --ak-c-icon--m-flip-down--AnimationTimingFunction
        );
    }

    :host([effect="shake"]) {
        --ak-c-icon--AnimationName: ak-shake;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-shake--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-shake--AnimationTimingFunction);
    }

    :host([effect="spin"]) {
        --ak-c-icon--AnimationName: ak-spin;
        --ak-c-icon--AnimationDuration: var(--ak-c-icon--m-spin--AnimationDuration);
        --ak-c-icon--AnimationTimingFunction: var(--ak-c-icon--m-spin--AnimationTimingFunction);
    }

    /* Decorative effects stop. Spin usually means "working", so it slows down instead. */
    @media (prefers-reduced-motion: reduce) {
        :host([effect]:not([effect="spin"])) {
            --ak-c-icon--AnimationName: none;
        }

        :host([effect="spin"]) {
            --ak-c-icon--AnimationDuration: calc(2 * var(--ak-c-icon--m-spin--AnimationDuration));
        }
    }
`;

//
export default styles;
