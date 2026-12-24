/**
 * @file Barrel file and default registry ('ak-label') for the Label component
 */

import { akLabel, type LabelProps } from "./Label/Label.builder.js";
import { Label, type Status } from "./Label/Label.component.js";

export { akLabel, Label };
export type { LabelProps, Status };

window.customElements.define("ak-label", Label);

declare global {
    interface HTMLElementTagNameMap {
        "ak-label": Label;
    }
}
