import "#components/ak-text-input";
import "#elements/forms/HorizontalFormElement";
import PFContent from "@patternfly/patternfly/components/Content/content.css";

import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { SlottedTemplateResult } from "#elements/types";

import { ObjectAttributeModelForm } from "#admin/object-attributes/renderAttributes";

import { ApplicationEntitlement, CoreApi, ModelEnum } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { CSSResult, html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-application-entitlement-form")
export class ApplicationEntitlementForm extends ObjectAttributeModelForm<
    ApplicationEntitlement,
    string
> {
    public static styles: CSSResult[] = [...super.styles, PFContent];

    public static override verboseName = msg("Application Entitlement");
    public static override verboseNamePlural = msg("Application Entitlements");

    public override size: PFSize = PFSize.Small;

    public model = ModelEnum.AuthentikCoreApplicationentitlement;

    @property({ type: String, attribute: "target-pk" })
    public targetPk?: string;

    protected override async loadInstance(pk: string): Promise<ApplicationEntitlement> {
        return aki(CoreApi).coreApplicationEntitlementsRetrieve({
            pbmUuid: pk,
        });
    }

    public override getSuccessMessage(): string {
        if (this.instance?.pbmUuid) {
            return msg("Successfully updated entitlement.");
        }

        return msg("Successfully created entitlement.");
    }

    protected override send(data: ApplicationEntitlement): Promise<unknown> {
        if (this.targetPk) {
            data.app = this.targetPk;
        }

        if (this.instance?.pbmUuid) {
            return aki(CoreApi).coreApplicationEntitlementsUpdate({
                pbmUuid: this.instance.pbmUuid || "",
                applicationEntitlementRequest: data,
            });
        }

        return aki(CoreApi).coreApplicationEntitlementsCreate({
            applicationEntitlementRequest: data,
        });
    }

    protected override renderForm(): SlottedTemplateResult {
        return html`<ak-text-input
                name="name"
                autocomplete="off"
                label=${msg("Entitlement Name")}
                placeholder=${msg("Type an entitlement name...")}
                value=${ifDefined(this.instance?.name)}
                required
                ?autofocus=${!this.instance}
            ></ak-text-input>
            ${this.renderObjectAttributes(this.objAttributes, this.instance)}`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-application-entitlement-form": ApplicationEntitlementForm;
    }
}
