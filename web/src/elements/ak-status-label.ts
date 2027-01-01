/**
 * @file Barrel file and default registry ('ak-status-label') for the StatusLabel component
 */

import { StatusLabel } from "./StatusLabel/StatusLabel.component";

export { StatusLabel };

window.customElements.define("ak-status-label", StatusLabel);

declare global {
    interface HTMLElementTagNameMap {
        "ak-status-label": StatusLabel;
    }
}
