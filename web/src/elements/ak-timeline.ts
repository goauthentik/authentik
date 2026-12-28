/**
 * @file Barrel file and default registry ('ak-timeline') for the Timeline component
 */

import { Timeline, type AppEvent } from "./Timeline/Timeline.component";

export { Timeline, type AppEvent };

window.customElements.define("ak-timeline", Timeline);

declare global {
    interface HTMLElementTagNameMap {
        "ak-timeline": Timeline;
    }
}
