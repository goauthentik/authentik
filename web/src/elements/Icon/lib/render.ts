/**
 * Turns icon data and the element's customisations into the node `ak-icon` renders.
 *
 * Ported from Iconify's `iconify-icon` web component (MIT, (c) Vjacheslav Trushkin; see
 * `LICENSE.iconify.txt` in this folder). The SVG geometry (viewBox, rotation, flips, sizing) is
 * `@iconify/utils`; what remains here is the choice between the three ways of drawing an icon:
 *
 * - "svg": an inline `<svg>`. The SVG is live DOM, so it passes through a sanitizer first.
 * - "mask": a CSS mask over `currentColor`, for single-colour icons.
 * - "bg": a CSS background image, for multi-colour icons.
 *
 * In "mask" and "bg" the SVG is a `data:` URL image, where browsers run no scripts and load
 * nothing.
 */
import { sanitizeHTML, SVGIconSanitizePolicy } from "#common/purify";

import type { IconifyIcon } from "@iconify/types";
import {
    defaultIconCustomisations,
    type IconifyIconCustomisations,
} from "@iconify/utils/lib/customisations/defaults";
import { flipFromString } from "@iconify/utils/lib/customisations/flip";
import { rotateFromString } from "@iconify/utils/lib/customisations/rotate";
import { defaultIconProps } from "@iconify/utils/lib/icon/defaults";
import { iconToSVG } from "@iconify/utils/lib/svg/build";
import { iconToHTML } from "@iconify/utils/lib/svg/html";
import { svgToURL } from "@iconify/utils/lib/svg/url";
import { match } from "ts-pattern";

import { html } from "lit";
import { styleMap } from "lit/directives/style-map.js";

/**
 * How to draw an icon. "style" picks whichever of "mask" or "bg" suits the icon; unset picks "svg"
 * unless the icon needs drawing as an image.
 */
export type IconRenderMode = "svg" | "bg" | "mask" | "style";

export interface IconRenderOptions {
    mode: IconRenderMode | null;
    width: string | null;
    height: string | null;
    rotate: string | null;
    flip: string | null;
    preserveAspectRatio: string | null;
}

/**
 * Content the inline-SVG sanitizer strips (SMIL `<animate>` and `<set>`, `<use>`) but which is
 * harmless inside an image. Iconify checks only for `<a`, to keep animations running.
 */
const IMAGE_ONLY_CONTENT = /<(?:a|set|use)/;

const imageMode = (body: string) => (body.includes("currentColor") ? "mask" : "bg");

export function getRenderMode(body: string, mode: IconRenderMode | null) {
    return match(mode)
        .with("svg", "bg", "mask", (forced) => forced)
        .with("style", () => imageMode(body))
        .otherwise(() => (IMAGE_ONLY_CONTENT.test(body) ? imageMode(body) : "svg"));
}

function toCustomisations(options: IconRenderOptions): IconifyIconCustomisations {
    const customisations: IconifyIconCustomisations = {
        ...defaultIconCustomisations,
        width: options.width || null,
        height: options.height || null,
        rotate: rotateFromString(options.rotate ?? ""),
    };

    flipFromString(customisations, options.flip ?? "");

    return customisations;
}

/** A bare number is a pixel count, as in the SVG `width` attribute. */
const toCSSSize = (value?: string) =>
    value ? value + (/^[-0-9.]+$/.test(value) ? "px" : "") : "inherit";

function renderImage(
    body: string,
    attributes: Record<string, string>,
    icon: IconifyIcon,
    mode: "bg" | "mask",
) {
    // The image keeps the icon's own dimensions and the span scales it to the rendered size.
    const { width, height } = { ...defaultIconProps, ...icon };
    const image = iconToHTML(body, { ...attributes, width: `${width}`, height: `${height}` });

    const style = styleMap({
        "--svg": svgToURL(image),
        "width": toCSSSize(attributes.width),
        "height": toCSSSize(attributes.height),
    });

    return html`<span part="icon" class=${mode} style=${style}></span>`;
}

export function renderIcon(icon: IconifyIcon, options: IconRenderOptions) {
    const { attributes, body } = iconToSVG(icon, toCustomisations(options));

    const svgAttributes: Record<string, string> = { ...attributes };

    if (options.preserveAspectRatio) {
        svgAttributes.preserveAspectRatio = options.preserveAspectRatio;
    }

    return match(getRenderMode(icon.body, options.mode))
        .with("svg", () =>
            sanitizeHTML(
                SVGIconSanitizePolicy,
                iconToHTML(body, { ...svgAttributes, part: "icon" }),
            ),
        )
        .with("bg", "mask", (mode) => renderImage(body, svgAttributes, icon, mode))
        .exhaustive();
}
