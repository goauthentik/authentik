import { css } from "lit";

export const styles = css`
    :host {
        display: inline-block;
        vertical-align: 0;
        color: var(--ak-c-icon--Color);
        height: var(--ak-c-icon--Height);
        width: var(--ak-c-icon--Width);
    }

    :host([inline]) {
        vertical-align: var(--ak-c-icon--VerticalAlign);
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

    :host([variant="custom"]) {
        --ak-c-icon--Color: var(--ak-c-icon--m-custom--Color);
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

    /* prettier-ignore */
    @keyframes ak-beat {
        0%, 90% { transform: scale(1); }
        45%     { transform: scale(var(--ak-a-beat--Scale)); }
    }

    @keyframes ak-bounce {
        0% {
            transform: scale(1, 1) translateY(0);
        }

        10% {
            transform: scale(var(--ak-a-bounce--StartScale)) translateY(0);
        }

        30% {
            transform: scale(var(--ak-a-bounce--JumpScale))
                translateY(var(--ak-a-bounce--JumpShift));
        }

        50% {
            transform: scale(var(--ak-a-bounce--LandScale)) translateY(0);
        }

        57% {
            transform: scale(1, 1) translateY(var(--ak-a-bounce--Rebound, -0.125em));
        }

        64% {
            transform: scale(1, 1) translateY(0);
        }

        100% {
            transform: scale(1, 1) translateY(0);
        }
    }

    /* prettier-ignore */
    @keyframes ak-fade {
        50% { opacity: var(--ak-a-fade--Opacity, 0.4); }
    }

    /* prettier-ignore */
    @keyframes ak-a-beat-fade {
        0%, 100% {
            opacity: var(--ak-a-beat-fade--Opacity, 0.4);
            transform: scale(1);
        }

        50% {
            opacity: 1;
            transform: scale(var(--ak-a-beat-fade--Scale, 1.125));
        }
    }

    @keyframes ak-flip {
        50% {
            transform: rotate3d(
                var(--ak-k-flip-x, 0),
                var(--ak-k-flip-y, 1),
                var(--ak-k-flip-z, 0),
                var(--ak-k-flip-angle, -180deg)
            );
        }
    }

    @keyframes ak-flip-vertical {
        50% {
            transform: rotate3d(
                var(--ak-k-flip-x, 1),
                var(--ak-k-flip-y, 0),
                var(--ak-k-flip-z, 0),
                var(--ak-k-flip-angle, -180deg)
            );
        }
    }

    /* prettier-ignore */
    @keyframes ak-shake {
        0%        { transform: rotate(-15deg); }
        4%        { transform: rotate(15deg); }
        8%, 24%   { transform: rotate(-18deg); }
        12%,28%   { transform: rotate(18deg); }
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

    :host([effect~="beat"]) [part="icon"] {
        animation-name: ak-beat;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--BeatDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--BeatTiming);
    }

    :host([effect~="bounce"]) [part="icon"] {
        animation-name: ak-bounce;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--BounceDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--BounceTiming);
    }

    :host([effect~="fade"]) [part="icon"] {
        animation-name: ak-fade;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--FadeDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--FadeTiming);
    }

    :host([effect~="beat-fade"]) [part="icon"] {
        animation-name: ak-a-beat-fade;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--FadeDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--FadeTiming);
    }

    :host([effect~="flip"]) [part="icon"] {
        animation-name: ak-flip;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--BeatDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--BeatTiming);
    }

    :host([effect~="flip-down"]) [part="icon"] {
        animation-name: ak-flip-vertical;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--BeatDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--BeatTiming);
    }

    :host([effect~="shake"]) [part="icon"] {
        animation-name: ak-shake;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--Duration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--SteadyTiming);
    }

    :host([effect~="spin"]) [part="icon"] {
        animation-name: ak-spin;
        animation-delay: var(--ak-a-animation--Delay);
        animation-direction: var(--ak-a-animation--Direction);
        animation-duration: var(--ak-a-animation--SpinDuration);
        animation-iteration-count: var(--ak-a-animation--IterationCount);
        animation-timing-function: var(--ak-a-animation--SteadyTiming);
    }
`;

//
export default styles;
