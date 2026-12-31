import { BaseStage } from "#flow/stages/base";
import { StageChallengeLike } from "#flow/types";

import { DeviceChallenge } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html, nothing } from "lit";
import { property } from "lit/decorators.js";

export class BaseDeviceStage<Tin extends StageChallengeLike, Tout> extends BaseStage<Tin, Tout> {
    @property({ attribute: false })
    deviceChallenge?: DeviceChallenge;

    @property({ type: Boolean })
    showBackButton = false;

    submit(payload: Tin): Promise<boolean> {
        return this.host?.submit(payload) || Promise.resolve();
    }

    public reset = () => {
        this.host?.reset?.();
    };

    protected renderReturnToDevicePicker() {
        if (!this.showBackButton) {
            return nothing;
        }

        return html`<button
            class="pf-c-button pf-m-secondary pf-m-block"
            type="button"
            @click=${this.reset}
        >
            ${msg("Select another authentication method")}
        </button>`;
    }
}
