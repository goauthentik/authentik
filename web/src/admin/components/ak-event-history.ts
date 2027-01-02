/**
 * @file Barrel file and default registry ('ak-event-history') for the EventHistory component
 */

import { EventHistory } from "./EventHistory/EventHistory.component";

export { EventHistory };

window.customElements.define("ak-event-history", EventHistory);

declare global {
    interface HTMLElementTagNameMap {
        "ak-event-history": EventHistory;
    }
}
