/**
 * @file Implementation code for the Alert component
 */

import Styles from "./Alert.styles";

import FAIcons from "#elements/Icons_impl/Icons.styles";

import { html, LitElement, PropertyValues } from "lit";
import { property } from "lit/decorators.js";

export enum Level {
    Warning = "warning",
    Info = "info",
    Success = "success",
    Danger = "danger",
}

export const levelNames = ["warning", "info", "success", "danger"] as const;

export type LevelName = (typeof levelNames)[number];

export type Levels = LevelName | `pf-m-${LevelName}`;

/**
 * @element ak-alert
 * @summary An in-page element that draws the user's attention to important details.
 *
 * Alerts are used to warn users of potential mistakes they can make, as well as in in-line
 * documentation.
 *
 * @attr {string} level - "warning" (default), "info", "success", or "danger". The legacy
 *   PatternFly modifier names (`pf-m-info`, etc.) are still accepted and normalized, because the
 *   markdown admonition pipeline and older call sites emit them.
 * @attr {boolean} inline - Flat, tinted presentation for use inside page content
 * @attr {boolean} plain - No border, background or padding
 * @attr {string} icon - Font Awesome class name for the icon
 *
 * @slot - The alert's message
 *
 * @csspart container - The alert's box
 * @csspart icon - The wrapper around the icon
 * @csspart title - The wrapper around the slotted message
 *
 * See the `Alert.root.css` file in this folder for the CSS Custom Properties that
 * control the appearance of this component.
 */
export class Alert extends LitElement {
    static readonly styles = [Styles, FAIcons];

    @property({ type: Boolean, reflect: true })
    public inline?: boolean;

    @property({ type: Boolean, reflect: true })
    public plain?: boolean;

    // CSS-only: drives `:host([level=...])` in Alert.styles.ts.
    @property({ reflect: true })
    public level: Level | Levels = Level.Warning;

    @property()
    public icon = "fa-exclamation-circle";

    protected override willUpdate(changed: PropertyValues<this>) {
        if (changed.has("level") && this.level?.startsWith("pf-m-")) {
            this.level = this.level.slice("pf-m-".length) as Levels;
        }
    }

    render() {
        return html`<div part="container">
            <div part="icon"><i aria-hidden="true" class="fas ${this.icon}"></i></div>
            <div part="title"><slot></slot></div>
        </div>`;
    }
}
