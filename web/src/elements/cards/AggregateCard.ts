import "#elements/ak-i";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import PFCard from "@patternfly/patternfly/components/Card/card.css";
import PFFlex from "@patternfly/patternfly/layouts/Flex/flex.css";

import { AKElement } from "#elements/Base";
import Styles from "#elements/cards/AggregateCard.css";
import { SlottedTemplateResult } from "#elements/types";

import { P4Disposition } from "#styles/patternfly/constants";

import { css, CSSResult, html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";

export interface IAggregateCard {
    icon?: string | null;
    label?: string | null;
    headerLink?: string | null;
    subtext?: string | null;
    tone: P4Disposition | null;
}

/**
 * Class AggregateCard
 * element ak-aggregate-card
 *
 * @slot - The main content of the card
 *
 * Card component with a specific layout for quick informational blurbs
 */
@customElement("ak-aggregate-card")
export class AggregateCard extends AKElement implements IAggregateCard {
    /**
     * If this contains an `fa-` style string, the FontAwesome icon specified will be shown next to
     * the header.
     *
     * @attr
     */
    @property({ type: String })
    public icon: string | null = null;

    /**
     * The title of the card.
     *
     * @attr
     */
    @property({ type: String })
    public label: string | null = null;

    /**
     * The optional tooltip of the card.
     *
     * @attr
     */
    @property({ type: String })
    public tooltip: string | null = null;

    /**
     * If this is non-empty, a link icon will be shown in the upper-right corner of the card.
     *
     * @attr
     */
    @property({ type: String })
    public headerLink: string | null = null;

    /**
     * If this is non-empty, a small-text footer will be shown at the bottom of the card
     *
     * @attr
     */
    @property({ type: String })
    public subtext: string | null = null;

    /**
     * If set, a colored banner is shown at the top of the card reflecting this tone.
     *
     * @attr
     */
    @property({ type: String, reflect: true })
    public tone: P4Disposition | null = null;

    public static styles: CSSResult[] = [
        PFCard,
        PFFlex,
        Styles,
        css`
            :host([tone]) .pf-c-card__header {
                margin-top: -3px;
            }
            :host([tone="success"]) .pf-c-card {
                border-top: 3px solid var(--pf-global--success-color--100);
            }
            :host([tone="warning"]) .pf-c-card {
                border-top: 3px solid var(--pf-global--warning-color--100);
            }
            :host([tone="danger"]) .pf-c-card {
                border-top: 3px solid var(--pf-global--danger-color--100);
            }
            :host([tone="neutral"]) .pf-c-card {
                border-top: 3px solid var(--pf-global--BorderColor--200);
            }
        `,
    ];

    renderInner(): SlottedTemplateResult {
        if (this.role === "status") {
            return html`<div class="status-container">
                <slot class="status-heading"></slot>
            </div>`;
        }

        return html`<slot></slot>`;
    }

    renderHeaderLink(): SlottedTemplateResult {
        if (!this.headerLink) {
            return nothing;
        }

        return html`<a href="${this.headerLink}">
            <ak-i icon="navigation.link" aria-hidden="true"></ak-i>
        </a>`;
    }

    render(): SlottedTemplateResult {
        return html`<section
            class="pf-c-card pf-c-card-aggregate"
            aria-labelledby="card-title"
            part="card"
        >
            <header
                part="card-header"
                class="pf-c-card__header pf-l-flex pf-m-justify-content-space-between"
            >
                <h1 part="card-title" class="pf-c-card__title" id="card-title">
                    ${this.icon ? html`<ak-i aria-hidden="true" icon="${this.icon}"></ak-i>` : nothing}
                    ${
                        this.tooltip
                            ? html`<pf-tooltip position="top" content=${this.tooltip}
                                  ><span>${this.label || nothing}</span></pf-tooltip
                              >`
                            : html`<span>${this.label || nothing}</span>`
                    }
                    ${this.renderHeaderLink()}
                </h1>
            </header>
            <div part="card-body" class="pf-c-card__body">
                ${this.renderInner()}
                ${
                    this.subtext
                        ? html`<p part="card-subtext" class="subtext">${this.subtext}</p>`
                        : nothing
                }
            </div>
            <div class="pf-c-card__footer"></div>
        </section>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-aggregate-card": AggregateCard;
    }
}
