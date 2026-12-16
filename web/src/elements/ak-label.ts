/**
 * @file Barrel file and default registry ('ak-label') for the Label component
 */

import { akLabel, type LabelProps } from "./Label/Label.builder";
import { Label, type LabelColor, type Status } from "./Label/Label.component";

export { akLabel, Label };
export type { LabelColor, LabelProps, Status };

window.customElements.define("ak-label", Label);

declare global {
    interface HTMLElementTagNameMap {
        "ak-label": Label;
    }
}
