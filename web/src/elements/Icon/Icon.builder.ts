import type { IconRenderMode } from "./Icon.component";

import { type ElementRest } from "#elements/types";

import type { IconifyIcon } from "@iconify/types";
import { spread } from "@open-wc/lit-helpers";

import { html } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";

export type IconProps = ElementRest & {
    icon: string | IconifyIcon;
    mode?: IconRenderMode;
    inline?: boolean;
    width?: string;
    height?: string;
    rotate?: string;
    flip?: string;
    label?: string;
};

/**
 * @returns {TemplateResult} A Lit template result containing the configured ak-icon element
 * @summary Helper function to create an Icon component programmatically
 *
 * @see {@link AkIcon} - The underlying web component
 */
export function akIcon(options: IconProps) {
    const { icon, mode, inline, width, height, rotate, flip, label, ...rest } = options;

    return html`
        <ak-icon
            ${spread(rest)}
            .icon=${icon}
            mode=${ifDefined(mode)}
            ?inline=${inline}
            width=${ifDefined(width)}
            height=${ifDefined(height)}
            rotate=${ifDefined(rotate)}
            flip=${ifDefined(flip)}
            label=${ifDefined(label)}
        ></ak-icon>
    `;
}
