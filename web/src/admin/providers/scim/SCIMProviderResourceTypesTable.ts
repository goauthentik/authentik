import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";
import PFList from "@patternfly/patternfly/components/List/list.css";

import { StaticTable } from "#elements/table/StaticTable";
import { RowType } from "#elements/table/Table";
import { TableColumn } from "#elements/table/TableColumn";
import { SlottedTemplateResult } from "#elements/types";

import renderDescriptionList from "#components/DescriptionList";

import { SCIMResourceType } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { html } from "lit-html";
import { customElement } from "lit/decorators.js";

@customElement("ak-provider-scim-resource-types-table")
export class SCIMProviderResourceTypeTable extends StaticTable<SCIMResourceType> {
    static styles = [...super.styles, PFDescriptionList, PFList];
    public expandable = true;
    public override label = msg("Advertised resource types", {
        id: "scim.resource-types.title.label",
    });
    protected override emptyStateMessage = msg("The destination advertised no resource types.", {
        id: "scim.resource-types.empty.description",
    });
    protected columns: TableColumn[] = [
        [msg("Name", { id: "scim.resource-types.name.label" })],
        [
            msg("Endpoint", {
                id: "scim.resource-types.endpoint.label",
            }),
        ],
        [
            msg("Schema", {
                id: "scim.resource-types.schema.label",
            }),
        ],
    ];

    protected renderExpanded(item: SCIMResourceType): SlottedTemplateResult {
        return html`<div>
            ${renderDescriptionList(
                [
                    [msg("ID", { id: "scim.resource-types.id.label" }), item.id || "-"],
                    [
                        msg("Description", { id: "scim.resource-types.description.label" }),
                        item.description || "-",
                    ],
                    [
                        msg("Schema extensions", {
                            id: "scim.resource-types.extensions.label",
                        }),
                        html`${
                            item.schemaExtensions.length
                                ? html`<ul class="pf-c-list">
                                      ${item.schemaExtensions.map(
                                          (extension) =>
                                              html`<li>
                                                  <code>${extension.schema}</code>
                                                  (${
                                                      extension.required
                                                          ? msg("Required", {
                                                                id: "scim.resource-types.extension-required.label",
                                                            })
                                                          : msg("Optional", {
                                                                id: "scim.resource-types.extension-optional.label",
                                                            })
                                                  })
                                              </li>`,
                                      )}
                                  </ul>`
                                : html`<p>
                                      ${msg("None advertised", {
                                          id: "scim.resource-types.no-extensions.label",
                                      })}
                                  </p>`
                        }`,
                    ],
                ],
                { horizontal: true },
            )}
        </div>`;
    }

    protected row(item: SCIMResourceType): RowType[] {
        return [
            html`${item.name}`,
            html`<code>${item.endpoint}</code>`,
            html`<code>${item.schema}</code>`,
        ];
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-scim-resource-types-table": SCIMProviderResourceTypeTable;
    }
}
