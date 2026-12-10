/**
 * @file Barrel file and default registry ('ak-expansion-toggle') for the ExpansionToggle component
 */

import { ExpansionToggle } from "./ExpansionToggle_impl/ExpansionToggle";
import {
    akExpansionToggle,
    type ExpansionToggleProps,
} from "./ExpansionToggle_impl/ExpansionToggle.builder";

export { akExpansionToggle, ExpansionToggle };
export type { ExpansionToggleProps };

window.customElements.define("ak-expansion-toggle", ExpansionToggle);

declare global {
    interface HTMLElementTagNameMap {
        "ak-expansion-toggle": ExpansionToggle;
    }
}
