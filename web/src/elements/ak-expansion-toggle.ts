/**
 * @file Barrel file and default registry ('ak-expansion-toggle') for the ExpansionToggle component
 */

import {
    akExpansionToggle,
    type ExpansionToggleProps,
} from "./ExpansionToggle/ExpansionToggle.builder";
import { ExpansionToggle } from "./ExpansionToggle/ExpansionToggle.component";

export { akExpansionToggle, ExpansionToggle };
export type { ExpansionToggleProps };

window.customElements.define("ak-expansion-toggle", ExpansionToggle);

declare global {
    interface HTMLElementTagNameMap {
        "ak-expansion-toggle": ExpansionToggle;
    }
}
