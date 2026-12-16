/**
 * @file Implementation code for the Label component
 */

import Styles from "./Label.styles";

import { classList } from "#elements/directives/class-list";
import FAIcons from "#elements/Icons_impl/Icons.styles";

import { html, LitElement, nothing, PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";

const labelColors = ["blue", "green", "orange", "red", "purple", "cyan", "gold", "gray"] as const;

export type LabelColor = (typeof labelColors)[number];

export const statusNames = [
    "danger",
    "error",
    "warning",
    "bad",
    "success",
    "good",
    "ok",
    "running",
    "info",
    "neutral",
    "unknown",
] as const;

export type Status = (typeof statusNames)[number];

type StatusDetail = [LabelColor, string];

// prettier-ignore
const chromeList: Record<Status, StatusDetail> = {
    danger:  ["red", "fa-times"],
    error:   ["red", "fa-times"],
    warning: ["orange", "fa-exclamation-triangle"],
    bad:     ["orange", "fa-exclamation-triangle"],
    success: ["green", "fa-check"],
    good:    ["green", "fa-check"],
    ok:      ["green", "fa-check"],
    running: ["blue", "fa-clock"],
    info:    ["gray", "fa-info-circle"],
    neutral: ["gray", "fa-times"],
    unknown: ["gray", "fa-question"],
};

// `status` comes from an attribute, so it can be any string, including `toString`.
const isStatus = (token?: string): token is Status =>
    token !== undefined && Object.hasOwn(chromeList, token);

export class Label extends LitElement {
    static readonly styles = [Styles, FAIcons];

    // Setting `status` will override setting `color`
    @property()
    status?: Status;

    @property()
    icon?: string;

    // CSS-only: the fill color. A recognized `status` overrides it.
    @property({ reflect: true })
    public color?: LabelColor;

    // CSS-only: reduced padding and font size.
    @property({ type: Boolean, reflect: true })
    public compact = false;

    // CSS-only: outlined rather than filled.
    @property({ type: Boolean, reflect: true })
    public outline = false;

    // CSS-only: strips padding, fill and border, for labels used as inline controls.
    @property({ type: Boolean, reflect: true })
    public utility = false;

    // This is *deliberately* not included in the slot lifecycle.  It is here
    // for child classes to provide their own labeling scheme.
    @state()
    label?: string;

    @state()
    protected hasSlottedIcon = false;

    private handleIconSlotChange = (ev: Event) => {
        const nodes = (ev.target as HTMLSlotElement).assignedNodes({ flatten: false });

        this.hasSlottedIcon = nodes.some(
            (n) =>
                n.nodeType === Node.ELEMENT_NODE ||
                (n.nodeType === Node.TEXT_NODE && (n.textContent ?? "").trim().length > 0),
        );
    };

    protected statusDetails: StatusDetail | [null, null] = [null, null];

    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);

        if (!changed.has("status")) return;

        if (this.status && !isStatus(this.status)) {
            console.warn(
                `${this.tagName.toLowerCase()}: '${this.status}' is not a valid status token.`,
            );
        }

        this.statusDetails = isStatus(this.status) ? chromeList[this.status] : [null, null];
    }

    get isIconPresent() {
        return Boolean(this.icon || this.statusDetails[0] || this.hasSlottedIcon);
    }

    getIcon() {
        const [_, iconClass] = this.statusDetails;
        const icon = this.icon ?? iconClass;

        return icon ? html`<i class="fas fa-fw ${icon}" aria-hidden="true"></i>` : nothing;
    }

    getColor() {
        const [colorName, _] = this.statusDetails;

        return colorName ? `status-${colorName}` : null;
    }

    render() {
        const iconClass = classList([this.isIconPresent && "has-content"]);
        const colorClass = classList([this.getColor()]);

        return html` <span part="label" class="${colorClass}">
            <span part="icon" class=${iconClass}
                ><slot name="icon" @slotchange=${this.handleIconSlotChange}
                    >${this.getIcon()}</slot
                ></span
            >
            <span part="text">${this.label ? this.label : html`<slot></slot>`}</span>
        </span>`;
    }
}
