import "#elements/forms/HorizontalFormElement";
import "#components/ak-text-input";
import { aki } from "#common/api/client";
import { PFSize } from "#common/enums";

import { ModelForm } from "#elements/forms/ModelForm";
import { SlottedTemplateResult } from "#elements/types";

import { AKSearchSelect } from "#components/ak-search-select-field";

import { groupSource } from "#admin/common/search-sources";

import { GroupLDAPSourceConnection, LDAPSource, SourcesApi } from "@goauthentik/api";

import { msg, str } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

@customElement("ak-source-ldap-group-form")
export class LDAPSourceGroupForm extends ModelForm<GroupLDAPSourceConnection, number> {
    public override size: PFSize = PFSize.Small;

    @property({ attribute: false })
    public source?: LDAPSource;

    public override getSuccessMessage(): string {
        return msg("Successfully connected group.");
    }

    protected override async loadInstance(pk: number): Promise<GroupLDAPSourceConnection> {
        return aki(SourcesApi).sourcesGroupConnectionsLdapRetrieve({
            id: pk,
        });
    }

    protected override async send(data: GroupLDAPSourceConnection) {
        data.source = this.source?.pk || "";

        return aki(SourcesApi).sourcesGroupConnectionsLdapCreate({
            groupLDAPSourceConnectionRequest: data,
        });
    }

    protected override renderForm(): SlottedTemplateResult {
        return html`<ak-form-element-horizontal label=${msg("Group")} name="group">
                ${AKSearchSelect({
                    name: "group",
                    source: groupSource,
                    placeholder: msg("Select a group..."),
                    blankable: false,
                })}
            </ak-form-element-horizontal>
            <ak-text-input
                name="identifier"
                label=${msg("LDAP Identifier")}
                placeholder=${msg("Type the unique LDAP identifier for this group...")}
                input-hint="code"
                required
                value=${ifDefined(this.instance?.identifier)}
                help=${msg(
                    str`The unique identifier of this object in LDAP, the value of the '${this.source?.objectUniquenessField}' attribute.`,
                )}
            >
            </ak-text-input>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-source-ldap-group-form": LDAPSourceGroupForm;
    }
}
