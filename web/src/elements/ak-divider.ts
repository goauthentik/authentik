/**
 * @file Barrel file and default registry ('ak-divider') for the Divider component
 */

import { akDivider, type DividerProps } from "./Divider/Divider.builder";
import { Divider, type DividerOrientation, type DividerVariant } from "./Divider/Divider.component";

export { akDivider, Divider };
export type { DividerProps, DividerOrientation, DividerVariant };

window.customElements.define("ak-divider", Divider);

declare global {
    interface HTMLElementTagNameMap {
        "ak-divider": Divider;
    }
}
