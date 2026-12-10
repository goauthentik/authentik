/**
 * @file Barrel file and default registry ('ak-expand') for the Expand component
 */

import { Expand } from "./Expand_impl/Expand";
import { akExpand, type ExpandProps } from "./Expand_impl/Expand.builder";

export { akExpand, Expand };
export type { ExpandProps };

window.customElements.define("ak-expand", Expand);

declare global {
    interface HTMLElementTagNameMap {
        "ak-expand": Expand;
    }
}
