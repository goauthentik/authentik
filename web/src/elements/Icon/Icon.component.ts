import Styles from "./Icon.styles";
import { lookupIcon } from "./lib/provider";
import { type IconRenderMode, renderIcon } from "./lib/render";

import type { IconifyIcon } from "@iconify/types";
import { IntersectionController } from "@lit-labs/observers/intersection-controller.js";
import { match } from "ts-pattern";

import { LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";

export type IconStatus = "loading" | "rendered" | "failed";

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

        // Throws, during this update, if no provider is registered for the icon's prefix.
        const result = lookupIcon(icon);

        if (!(result instanceof Promise)) {
            this.data = result;

            return;
        }

        this.data = undefined;

        // Results for an icon no longer asked for are dropped.
        result.then(
            (data) => {
                if (this.icon === icon) this.data = data;
            },
            (error: unknown) => {
                console.warn(`ak-icon: could not load the icon "${icon}"`, error);

                if (this.icon === icon) this.data = null;
            },
        );
    }

    render() {
        // The observer has not reported until after the first render, so start out visible.
        const visible = this.noobserver || this.#visibility.value !== false;

        if (!this.data || !visible) {
            return nothing;
        }

        const { mode, width, height, rotate, flip, preserveAspectRatio } = this;

        return renderIcon(this.data, { mode, width, height, rotate, flip, preserveAspectRatio });
    }
}
