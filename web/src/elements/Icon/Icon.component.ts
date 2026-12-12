/* Portions of this code are derived or copied from
   [iconify-icon](https://github.com/iconify/iconify/tree/main/iconify-icon/icon) by Vjacheslav
   Trushkin, which is released under the MIT license.  A copy of Trushkin's copyright notice and
   license can be found in the [LICENSE](./LICENSE.iconify.txt) file.
 */

import Styles from "./Icon.styles";
import { IconRegistry, iconRegistry } from "./IconRegistry";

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

import { html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";

export type IconStatus = "loading" | "rendered" | "failed";

// Icon rendering mode. The default is "svg", and that holds when it's unset. If the sanitizer
// (defined in `common/purify`) detects unsafe directives (animation, mostly), it's turned into a
// CSS image instead, which sandboxes the content, or `mask` if the body uses `currentColor`, since
// that's the only mode that honors that. Try not to use `mask`, the rendering is often poor on
// Safari, which is why we abandoned it in the last experiment.
export type IconRenderMode = "svg" | "bg" | "mask" | "style";

// These next three (Effect, Size, Variant) are documented here, but because they're pure CSS that
// take effect due to settings on the tag, they have no corresponding fields on the component.
export const iconEffects = [
    "beat",
    "bounce",
    "fade",
    "beat-fade",
    "flip",
    "flip-down",
    "shake",
    "spin",
] as const;

export type IconEffect = (typeof iconEffects)[number];

export const iconSizes = ["sm", "md", "lg", "xl"] as const;

export type IconSize = (typeof iconSizes)[number];

export const iconVariants = ["danger", "warning", "success", "info"] as const;

export type IconVariant = (typeof iconVariants)[number];

const imageMode = (body: string) => (body.includes("currentColor") ? "mask" : "bg");

// In SVG `width`, a bare number is a pixel count.
const toCSSSize = (value?: string) =>
    value ? value + (/^[-0-9.]+$/.test(value) ? "px" : "") : "inherit";

// Each unknown icon is only reported once no matter how often it's requested
const reportedNames = new Set<string>();

// These are stripped by `purify`, but they're allowed in an image because they're sandboxed by the
// CSS renderer and can't reach out to do structural damage.
const IMAGE_ONLY_CONTENT = /<(?:a|set|use)/;

/**
 * @element ak-i
 * @summary Draws an icon given as Iconify icon data, or as a name looked up in `iconRegistry`.
 *
 * A Lit port of Iconify's `iconify-icon` web component (https://iconify.design, MIT, (c) Vjacheslav
 * Trushkin; see `LICENSE.iconify.txt`).
 */

export class Icon extends LitElement {
    static readonly styles = [Styles];

    @property()
    public icon: IconifyIcon | string | null = null;

    @property({ type: String, reflect: true })
    public mode: IconRenderMode | null = null;

    @property({ type: String, reflect: true })
    public width: string | null = null;

    @property({ type: String, reflect: true })
    public height: string | null = null;

    @property({ type: String })
    public rotate: string | null = null;

    @property({ type: String })
    public flip: string | null = null;

    @property({ type: String, attribute: "preserveaspectratio" })
    public preserveAspectRatio: string | null = null;

    @property({ type: String })
    public label: string | null = null;

    @property({ type: String, attribute: "variant" })
    public variant?: string;

    @property({ type: String, attribute: "size" })
    public size?: string;

    @property({ type: String, attribute: "effect" })
    public effect?: string;

    // iconify-icon uses `undefined` to mean loading and `null` to mean "not found"
    @state()
    protected data?: IconifyIcon | null;

    #internals = this.attachInternals();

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

        this.data = iconRegistry.findIcon(icon);

        if (!this.data && process.env.NODE_ENV !== "production" && !reportedNames.has(icon)) {
            reportedNames.add(icon);

            console.warn(`ak-i: no catalog in iconRegistry has an icon named "${icon}"`);
        }
    }

    #catalogsChanged = () => {
        if (typeof this.icon === "string") {
            this.load(this.icon);
        }
    };

    public override connectedCallback() {
        super.connectedCallback();
        iconRegistry.addEventListener(IconRegistry.changeEvent, this.#catalogsChanged);

        // The catalogs may have changed while this icon was out of the document.
        if (this.hasUpdated) {
            this.#catalogsChanged();
        }
    }

    public override disconnectedCallback() {
        iconRegistry.removeEventListener(IconRegistry.changeEvent, this.#catalogsChanged);
        super.disconnectedCallback();
    }

    getRenderMode(body: string, mode: IconRenderMode | null) {
        return match(mode)
            .with("svg", "bg", "mask", (forced) => forced)
            .with("style", () => imageMode(body))
            .otherwise(() => (IMAGE_ONLY_CONTENT.test(body) ? imageMode(body) : "svg"));
    }

    get customisations(): IconifyIconCustomisations {
        // If one size is given but the other isn't, setting the unset one to `null` is Iconfiy's
        // token to the customizer to derive the aspect ratio.
        const sized = Boolean(this.width || this.height);

        const customisations = {
            ...defaultIconCustomisations,
            width: this.width || (sized ? null : "unset"),
            height: this.height || (sized ? null : "unset"),
            rotate: rotateFromString(this.rotate ?? ""),
        };

        flipFromString(customisations, this.flip ?? "");

        return customisations;
    }

    // Shoves the SVG into a CSS SVG-as-URL string, which lets the CSS engine render it as content.
    // This isn't a very reliable technique; Safari will often produce jagged or poorly dithered
    // icons.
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
        if (!this.data) {
            return nothing;
        }

        return this.renderIcon(this.data);
    }
}
