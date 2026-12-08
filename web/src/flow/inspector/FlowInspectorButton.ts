import "#elements/ak-i";
import PFButton from "@patternfly/patternfly/components/Button/button.css";

import { AKElement } from "#elements/Base";
import { listen } from "#elements/decorators/listen";
import { CapabilitiesEnum, WithCapabilitiesConfig } from "#elements/mixins/capabilities";

import { AKFlowAdvanceEvent, AKFlowInspectorChangeEvent } from "#flow/events";

import { msg } from "@lit/localize";
import { html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";

// Custom implementation because there are rules for when to show this.

@customElement("ak-flow-inspector-button")
export class FlowInspectorButton extends WithCapabilitiesConfig(AKElement) {
    public static readonly styles = [PFButton];

    @property({ type: Boolean, reflect: true })
    public open = false;

    @state()
    private available = false;

    @state()
    private loaded = false;

    @listen(AKFlowInspectorChangeEvent, { target: window })
    protected _onInspectorToggle = (ev: AKFlowInspectorChangeEvent) => {
        this.open = ev.open;
    };

    public override connectedCallback() {
        super.connectedCallback();
        const inspector = new URLSearchParams(window.location.search).get("inspector");
        this.available = this.can(CapabilitiesEnum.CanDebug) || typeof inspector === "string";
        this.open = inspector === "" || inspector === "open";
    }

    protected toggle = () => {
        this.open = !this.open;
    };

    public override render() {
        return this.open || !this.available
            ? nothing
            : html`<button
                  aria-label=${this.open ? msg("Close flow inspector") : msg("Open flow inspector")}
                  aria-expanded=${this.open ? "true" : "false"}
                  class="inspector-toggle pf-c-button pf-m-primary"
                  aria-controls="flow-inspector"
                  @click=${this.toggle}
              >
                  <ak-i icon="action.inspect" aria-hidden="true"></ak-i>
              </button>`;
    }

    public override firstUpdated(changed: PropertyValues<this>) {
        super.firstUpdated(changed);

        if (this.open) {
            window.dispatchEvent(new AKFlowAdvanceEvent());
        }
    }

    // Only load the inspector if the user requests it. It should hydrate automatically
    public override updated(changed: PropertyValues<this>) {
        super.updated(changed);

        if (changed.has("open") && this.open && !this.loaded) {
            import("#flow/inspector/FlowInspector").then(() => {
                this.loaded = true;
            });
        }

        const drawer = document.getElementById("flow-drawer");

        if (changed.has("open") && drawer) {
            if (this.open) {
                drawer.setAttribute("expanded", "");
            } else {
                drawer.removeAttribute("expanded");
            }
        }
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-flow-inspector-button": FlowInspectorButton;
    }
}
