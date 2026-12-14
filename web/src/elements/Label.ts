/**
 * @file Barrel file and default registry ('ak-label') for the Label component
 */
import { Label } from "./Label_impl/Label";
import { akLabel, type LabelProps } from "./Label_impl/Label.builder";

export { akLabel, Label };
export type { LabelProps };

window.customElements.define("ak-label", Label);

declare global {
    interface HTMLElementTagNameMap {
        "ak-label": Label;
    }
}
