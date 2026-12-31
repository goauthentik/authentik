import "#flow/FormStatic";
import "#flow/components/ak-flow-card";
import { WithBrandConfig } from "#elements/mixins/branding";
import { SlottedTemplateResult } from "#elements/types";

import { FlowUserDetails } from "#flow/FormStatic";
import { BaseStage } from "#flow/stages/base";

import { SessionEndChallenge } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html, nothing } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-stage-session-end")
export class SessionEnd extends WithBrandConfig(BaseStage<SessionEndChallenge, unknown>) {
    getText(challenge: SessionEndChallenge) {
        if (challenge.overviewUrl && challenge.invalidationFlowUrl) {
            return msg(
                str`You've logged out of ${challenge.applicationName}. You can go back to the overview to launch another application, or log out of your ${this.brandingTitle} account.`,
            );
        } else if (challenge.invalidationFlowUrl) {
            return msg(
                str`You've logged out of ${challenge.applicationName}. You can log out of your ${this.brandingTitle} account.`,
            );
        }

        return msg(str`You've logged out of ${challenge.applicationName}.`);
    }

    protected render(): SlottedTemplateResult {
        const { challenge } = this;

        if (!challenge) {
            return nothing;
        }

        return html`<ak-flow-card .challenge=${challenge}>
            <form class="pf-c-form">
                ${FlowUserDetails({ challenge })}

                <p>${this.getText(challenge)}</p>
                ${
                    challenge.overviewUrl
                        ? html`<a href="${challenge.overviewUrl}" class="pf-c-button pf-m-primary">
                              ${msg("Go back to overview")}
                          </a>`
                        : nothing
                }
                ${
                    challenge.invalidationFlowUrl
                        ? html`
                              <a
                                  href="${challenge.invalidationFlowUrl}"
                                  class="pf-c-button pf-m-secondary"
                                  id="logout"
                              >
                                  ${msg(str`Log out of ${challenge.brandName}`)}
                              </a>
                          `
                        : nothing
                }
                ${
                    challenge.applicationLaunchUrl && challenge.applicationName
                        ? html`
                              <a
                                  href="${challenge.applicationLaunchUrl}"
                                  class="pf-c-button pf-m-secondary"
                              >
                                  ${msg(str`Log back into ${challenge.applicationName}`)}
                              </a>
                          `
                        : nothing
                }
            </form>
        </ak-flow-card>`;
    }
}

export default SessionEnd;

declare global {
    interface HTMLElementTagNameMap {
        "ak-stage-session-end": SessionEnd;
    }
}
