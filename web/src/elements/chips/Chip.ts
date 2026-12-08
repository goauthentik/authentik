import "#elements/ak-i";
import "@patternfly/elements/pf-tooltip/pf-tooltip.js";
import Styles from "./styles.css";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFChip from "@patternfly/patternfly/components/Chip/chip.css";

import { AKElement } from "#elements/Base";

import { msg } from "@lit/localize";
import { CSSResult, html, nothing, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-chip")
export class Chip extends AKElement {
    @property()
    value?: number | string;

    @property({ type: Boolean })
    removable = false;

    static styles: CSSResult[] = [PFButton, PFChip, Styles];

    render(): TemplateResult {
        return html`<li class="pf-c-chip-group__list-item">
            <div class="pf-c-chip" part="chip">
                <span class="pf-c-chip__text">
                    <slot></slot>
                </span>
                ${
                    this.removable
                        ? html`<button
                              class="pf-c-button pf-m-plain"
                              type="button"
                              @click=${() => {
                                  this.dispatchEvent(
                                      new CustomEvent("remove", {
                                          bubbles: true,
                                          composed: true,
                                      }),
                                  );
                              }}
                          >
                              <pf-tooltip position="right" content=${msg("Remove item")}>
                                  <ak-i icon="action.deselect" aria-hidden="true"></ak-i>
                              </pf-tooltip>
                          </button>`
                        : nothing
                }
            </div>
        </li>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-chip": Chip;
    }
}
