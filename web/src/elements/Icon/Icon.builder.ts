import type { IconEffect, IconRenderMode, IconVariant, IconSize } from "./Icon.component";
import type { IconName } from "./IconRegistry";

import { type ElementRest } from "#elements/types";

import type { IconifyIcon } from "@iconify/types";
import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type IconProps = ElementRest & {
    icon: IconName | IconifyIcon;
    mode?: IconRenderMode;
    inline?: boolean;
    size?: IconSize;
    variant?: IconVariant;
    effect?: IconEffect;
    width?: string;
    height?: string;
    rotate?: string;
    flip?: string;
    label?: string;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-i element
 * @summary Helper function to create an Icon component programmatically
 *
 * @see {@link Icon} - The underlying web component
 */
export function akIcon(options: IconProps) {
    const {
        icon,
        mode,
        inline,
        size,
        variant,
        effect,
        width,
        height,
        rotate,
        flip,
        label,
        ...rest
    } = options;

    return html`
        <ak-i
            ${spread(rest)}
            .icon=${icon}
            mode=${ifDefined(mode)}
            ?inline=${inline}
            size=${ifDefined(size)}
            variant=${ifDefined(variant)}
            effect=${ifDefined(effect)}
            width=${ifDefined(width)}
            height=${ifDefined(height)}
            rotate=${ifDefined(rotate)}
            flip=${ifDefined(flip)}
            label=${ifDefined(label)}
        ></ak-i>
    `;
}
