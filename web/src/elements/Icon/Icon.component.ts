/* Portions of this code are derived or copied from
   [iconfiy-icon](https://github.com/iconify/iconify/tree/main/iconify-icon/icon) by Vjacheslav
   Trushkin, which is released under the MIT license.  A copy of Trushkin's copyright notice and
   license can be found in the [LICENSE](./lib/LICENSE.iconify.txt) file.
 */

import Styles from "./Icon.styles";
import { lookupIcon } from "./lib/provider";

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
import { IntersectionController } from "@lit-labs/observers/intersection-controller.js";
import { match } from "ts-pattern";

import { html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";

export type IconStatus = "loading" | "rendered" | "failed";

// Mode with which to draw the icon. Default is "svg". We have found that the `mask` setting is
// unreliable in its quality, especially on Safari; don't use it.
export type IconRenderMode = "svg" | "bg" | "mask" | "style";

const imageMode = (body: string) => (body.includes("currentColor") ? "mask" : "bg");

// In SVG `width`, a bare number in a pixel count.
const toCSSSize = (value?: string) =>
    value ? value + (/^[-0-9.]+$/.test(value) ? "px" : "") : "inherit";

// These are stripped by the sanitizer, but they're permissible within an image because they're
// sandboxed by the format and cannot cause harm.
const IMAGE_ONLY_CONTENT = /<(?:a|set|use)/;

/**
 * @element ak-icon
 * @summary Our icon component, but dependent upon the
 *
 * A Lit port of Iconify's `iconify-icon` web component (https://iconify.design, MIT, (c) Vjacheslav
 * Trushkin; see `lib/LICENSE.iconify.txt`).
 */

export class Icon extends LitElement {
    static readonly styles = [Styles];

    @property()
    public icon: IconifyIcon | string | null = null;

    @property({ type: String, reflect: true })
    public mode: IconRenderMode | null = null;

    @property({ type: Boolean, reflect: true })
    public inline = false;

    @property({ type: String })
    public width: string | null = null;

    @property({ type: String })
    public height: string | null = null;

    @property({ type: String })
    public rotate: string | null = null;

    @property({ type: String })
    public flip: string | null = null;

    @property({ type: String, attribute: "preserveaspectratio" })
    public preserveAspectRatio: string | null = null;

    @property({ type: Boolean })
    public noobserver = false;

    @property({ type: String })
    public label: string | null = null;

    // iconfiy-icon uses `undefined` to mean loading and `null` to mean "not found"
    @state()
    protected data?: IconifyIcon | null;

    #internals = this.attachInternals();

    // Since I'm new to using this controller: the callback only gets items for which the intesection
    // state has *changed*, not all of the items in which it has registered an interest. Without any
    // root specified in the options, the default is the viewport.  This is "a visibility monitor
    // whose value is "Is the current `this` at all visible in the viewport?"
    #visibility = new IntersectionController(this, {
        callback: (items) => items.some((item) => item.isIntersecting),
    });

    public get status(): IconStatus {
        return match(this.data)
            .with(undefined, () => "loading" as const)
            .with(null, () => "failed" as const)
            .otherwise(() => "rendered" as const);
    }

    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);

        if (changed.has("icon")) {
            this.load(this.icon);
        }

        if (changed.has("label")) {
            this.#internals.role = this.label ? "img" : null;
            this.#internals.ariaLabel = this.label;
            this.#internals.ariaHidden = this.label ? null : "true";
        }
    }

    protected load(icon: string | IconifyIcon | null) {
        if (!icon) {
            this.data = undefined;

            return;
        }

        if (typeof icon === "object") {
            this.data = icon;

            return;
        }

        const result = lookupIcon(icon);

        if (!(result instanceof Promise)) {
            this.data = result;

            return;
        }

        this.data = undefined;

        // Results for an icon no longer asked for are dropped.
        result.then(
            (data) => {
                if (this.icon === icon) {
                    this.data = data;
                }
            },
            (error: unknown) => {
                console.warn(`ak-icon: could not load the icon "${icon}"`, error);

                if (this.icon === icon) {
                    this.data = null;
                }
            },
        );
    }

    getRenderMode(body: string, mode: IconRenderMode | null) {
        return match(mode)
            .with("svg", "bg", "mask", (forced) => forced)
            .with("style", () => imageMode(body))
            .otherwise(() => (IMAGE_ONLY_CONTENT.test(body) ? imageMode(body) : "svg"));
    }

    get customisations(): IconifyIconCustomisations {
        const customisations = {
            ...defaultIconCustomisations,
            width: this.width || null,
            height: this.height || null,
            rotate: rotateFromString(this.rotate ?? ""),
        };

        flipFromString(customisations, this.flip ?? "");
        return customisations;
    }

    renderImage(
        body: string,
        attrs: Record<string, string>,
        icon: IconifyIcon,
        mode: "bg" | "mask",
    ) {
        const { width, height } = { ...defaultIconProps, ...icon };
        const image = iconToHTML(body, { ...attrs, width: `${width}`, height: `${height}` });

        const style = styleMap({
            "--svg": svgToURL(image),
            "width": toCSSSize(attrs.width),
            "height": toCSSSize(attrs.height),
        });

        return html`<span part="icon" class=${mode} style=${style}></span>`;
    }

    renderIcon(data: IconifyIcon) {
        const { attributes, body } = iconToSVG(data, this.customisations);

        const svgAttributes: Record<string, string> = { ...attributes };

        if (this.preserveAspectRatio) {
            svgAttributes.preserveAspectRatio = this.preserveAspectRatio;
        }

        return match(this.getRenderMode(data.body, this.mode))
            .with("svg", () =>
                sanitizeHTML(
                    SVGIconSanitizePolicy,
                    iconToHTML(body, { ...svgAttributes, part: "icon" }),
                ),
            )
            .with("bg", "mask", (mode) => this.renderImage(body, svgAttributes, data, mode))
            .exhaustive();
    }

    render() {
        const visible = this.noobserver || this.#visibility.value !== false;
        if (!this.data || !visible) {
            return nothing;
        }

        this.renderIcon(this.data);
    }
}
