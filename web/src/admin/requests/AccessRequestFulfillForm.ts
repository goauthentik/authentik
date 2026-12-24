import "#components/ak-text-input";
import "#elements/CodeEditor/ak-code-editor";
import "#components/ak-radio-input";
import { aki } from "#common/api/client";

import { Form } from "#elements/forms/Form";
import { WithSession } from "#elements/mixins/session";
import { SlottedTemplateResult } from "#elements/types";

import {
    GrantRequest,
    PatchedGrantRequestFulfillRequest,
    RequestsApi,
    RequestStatus,
} from "@goauthentik/api";

import { ifDefined } from "lit-html/directives/if-defined.js";
import YAML from "yaml";

import { msg } from "@lit/localize";
import { html, nothing } from "lit-html";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-access-request-fulfill-form")
export class AccessRequestFulfillForm extends WithSession(Form<PatchedGrantRequestFulfillRequest>) {
    @property({ type: Object })
    request?: GrantRequest;

    public static override createLabel = msg("Fulfill request");
    public static submitVerb: string = msg("Submit");

    protected async send(data: PatchedGrantRequestFulfillRequest): Promise<unknown> {
        return aki(RequestsApi).requestsGrantRequestsFulfillPartialUpdate({
            uuid: this.request?.uuid || "",
            patchedGrantRequestFulfillRequest: data,
        });
    }

    protected renderForm(): SlottedTemplateResult | null {
        return html`
            <ak-text-input
                label=${msg("Requester")}
                required
                readonly
                value="${ifDefined(this.request?.createdBy.username)}"
            ></ak-text-input>
            <ak-text-input
                label=${msg("Fulfiller")}
                required
                readonly
                value="${ifDefined(this.currentUser?.username)}"
            ></ak-text-input>
            ${
                this.request?.requestedNonExpiring
                    ? html`<ak-text-input
                          label=${msg("Access duration")}
                          readonly
                          value=${msg("Does not expire")}
                          help=${msg("If approved, this access lasts until it is revoked.")}
                      ></ak-text-input>`
                    : nothing
            }
            <ak-radio-input
                label=${msg("Status")}
                required
                name="status"
                .options=${[
                    {
                        label: msg("Approved"),
                        value: RequestStatus.Approved,
                        default: true,
                    },
                    {
                        label: msg("Denied"),
                        value: RequestStatus.Denied,
                    },
                ]}
            ></ak-radio-input>
            <ak-form-element-horizontal label=${msg("Requestor notes")}>
                <pre>${JSON.stringify(this.request?.requesterData, null, 4)}</pre>
            </ak-form-element-horizontal>
            <ak-form-element-horizontal label=${msg("Data")} name="data">
                <ak-code-editor mode="yaml" value="${YAML.stringify({})}"> </ak-code-editor>
            </ak-form-element-horizontal>
        `;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-access-request-fulfill-form": AccessRequestFulfillForm;
    }
}
