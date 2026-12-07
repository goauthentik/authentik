import { akIcon, type IconProps } from "./Icon/Icon.builder";
import { Icon } from "./Icon/Icon.component";

export { akIcon, Icon };
export type { IconProps };

window.customElements.define("ak-i", Icon);

declare global {
    interface HTMLElementTagNameMap {
        "ak-i": Icon;
    }
}
