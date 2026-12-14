/**
 * @file Barrel file and default registry ('ak-expand') for the Expand component
 */

import { akExpand, type ExpandProps } from "./Expand/Expand.builder";
import { Expand } from "./Expand/Expand.component";

export { akExpand, Expand };
export type { ExpandProps };

window.customElements.define("ak-expand", Expand);

declare global {
    interface HTMLElementTagNameMap {
        "ak-expand": Expand;
    }
}
