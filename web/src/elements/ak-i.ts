import { akIcon, type IconProps } from "./Icon/Icon.builder";
import { Icon } from "./Icon/Icon.component";
import type { IconName } from "./Icon/IconRegistry";

export { akIcon, Icon };
export type { IconName, IconProps };

window.customElements.define("ak-i", Icon);

declare global {
    interface HTMLElementTagNameMap {
        "ak-i": Icon;
    }
}
