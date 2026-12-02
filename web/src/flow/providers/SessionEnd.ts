import "#flow/FormStatic";
import "#flow/components/ak-flow-card";
import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFForm from "@patternfly/patternfly/components/Form/form.css";
import PFFormControl from "@patternfly/patternfly/components/FormControl/form-control.css";
import PFLogin from "@patternfly/patternfly/components/Login/login.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";

import { WithBrandConfig } from "#elements/mixins/branding";
import { SlottedTemplateResult } from "#elements/types";

import { FlowUserDetails } from "#flow/FormStatic";
import { BaseStage } from "#flow/stages/base";

import { SessionEndChallenge } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { CSSResult, html, nothing } from "lit";
import { customElement } from "lit/decorators.js";

@customElement("ak-stage-session-end")
export class SessionEnd extends WithBrandConfig(BaseStage<SessionEndChallenge, unknown>) {
    static styles: CSSResult[] = [PFLogin, PFForm, PFFormControl, PFTitle, PFButton];

    getText(challenge: SessionEndChallenge) {
        if (challenge.overviewUrl && challenge.invalidationFlowUrl) {
            return msg(
                str`You've signed out of ${challenge.applicationName}. You can go back to the overview to launch another application, or sign out of your ${this.brandingTitle} account.`,
                {
                    id: "auth.flow.session-end.with-overview",
                    desc: "Shown after signing out of one application, with a link back to the overview.",
                },
            );
        } else if (challenge.invalidationFlowUrl) {
            return msg(
                str`You've signed out of ${challenge.applicationName}. You can sign out of your ${this.brandingTitle} account.`,
                {
                    id: "auth.flow.session-end.without-overview",
                    desc: "Shown after signing out of one application when the overview is unavailable.",
                },
            );
        }

        return msg(str`You've signed out of ${challenge.applicationName}.`, {
            id: "auth.flow.session-end.title",
            desc: "Heading shown after signing out of one application.",
        });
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
                                  ${msg(str`Sign out of ${challenge.brandName}`, { id: "auth.flow.session-end.sign-out-brand", desc: "Button that also signs the user out of their authentik account." })}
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
