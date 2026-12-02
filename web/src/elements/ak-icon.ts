import { akIcon, type IconProps } from "./Icon/Icon.builder";
import { AkIcon } from "./Icon/Icon.component";

export { akIcon, AkIcon };
export type { IconProps };

window.customElements.define("ak-icon", AkIcon);

declare global {
    interface HTMLElementTagNameMap {
        "ak-icon": AkIcon;
    }
}
