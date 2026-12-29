/**
 * @file Barrel file and default registry ('ak-event-timeline') for the EventTimeline component
 */

import { EventTimeline } from "./EventTimeline/EventTimeline.component";

export { EventTimeline };

window.customElements.define("ak-event-timeline", EventTimeline);

declare global {
    interface HTMLElementTagNameMap {
        "ak-event-timeline": EventTimeline;
    }
}
