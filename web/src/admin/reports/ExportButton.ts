import PFButton from "@patternfly/patternfly/components/Button/button.css";
import PFContent from "@patternfly/patternfly/components/Content/content.css";
import PFDescriptionList from "@patternfly/patternfly/components/DescriptionList/description-list.css";

import { PFSize } from "#common/enums";
import { parseAPIResponseError } from "#common/errors/network";
import { docLink } from "#common/global";

import { AKElement } from "#elements/Base";
import { modalInvoker } from "#elements/dialogs";
import { ConfirmationForm } from "#elements/forms/ConfirmationForm";
import { showAPIErrorMessage } from "#elements/messages/MessageContainer";
import { WithBrandConfig } from "#elements/mixins/branding";
import { CapabilitiesEnum, WithCapabilitiesConfig } from "#elements/mixins/capabilities";
import { WithLicenseSummary } from "#elements/mixins/license";
import { SlottedTemplateResult } from "#elements/types";

import renderDescriptionList, { DescriptionPair } from "#components/DescriptionList";

import { msg, str } from "@lit/localize";
import { CSSResult, html, nothing, PropertyValues } from "lit";
import { customElement, property, state } from "lit/decorators.js";

@customElement("ak-reports-export-button")
export class ExportButton extends WithCapabilitiesConfig(
    WithBrandConfig(WithLicenseSummary(AKElement)),
) {
    public static styles: CSSResult[] = [PFButton, PFContent, PFDescriptionList];

    //#region Properties

    @property({ attribute: false })
    public createExport: ((params: Record<string, string | undefined>) => Promise<void>) | null =
        null;

    @property({ attribute: false })
    public exportParams: () => Promise<Record<string, string | undefined>> = () =>
        Promise.resolve({});

    @state()
    protected params: Record<string, string | undefined> = {};

    // safest display setting for a button
    protected cachedDisplay = "inline-block";

    //#endregion

    //#region Event Listeners

    protected confirmListener = () => {
        if (typeof this.createExport !== "function") {
            throw new TypeError("`createExport` property must be a function");
        }

        return this.createExport(this.params).catch(async (error) => {
            const apiError = await parseAPIResponseError(error);
            showAPIErrorMessage(apiError);
        });
    };

    protected openListener = async (): Promise<void> => {
        this.params = await this.exportParams();
    };

    //#endregion

    //#region Lifecycle

    // memoize what the button would be if it were visible:
    public override connectedCallback() {
        super.connectedCallback();
        const detectedDisplay = getComputedStyle(this).display;

        if (detectedDisplay) {
            this.cachedDisplay = detectedDisplay;
        }
    }

    // Take it out of the DOM flow if it's not enabled
    protected override willUpdate(changed: PropertyValues<this>) {
        super.willUpdate(changed);
        this.style.display = this.hasEnterpriseLicense ? this.cachedDisplay : "none";
    }

    //#endregion

    //#region Render

    protected renderBody = (): SlottedTemplateResult => {
        if (!this.can(CapabilitiesEnum.CanSaveReports)) {
            return html`<p>
                    ${msg(
                        "Data exports are not available as storage for reports is not configured.",
                    )}
                </p>
                <a href=${docLink("install-config/configuration/#storage-settings")}
                    >${msg("Learn more")}</a
                >`;
        }

        return html`<p>
                ${msg(
                    str`${this.brand.brandingTitle} will collect all objects with the specified parameters:`,
                )}
            </p>
            <br />
            ${renderDescriptionList(
                Object.keys(this.params)
                    .filter((key) => {
                        if (key === "page" || key === "pageSize") return false;

                        return !!this.params[key];
                    })
                    .map((key): DescriptionPair => {
                        return [key, html`<pre>${this.params[key]}</pre>`];
                    }),
                { horizontal: true, compact: true },
            )}`;
    };

    protected override render(): SlottedTemplateResult {
        if (!this.hasEnterpriseLicense) {
            return nothing;
        }

        return html`<button
            class="pf-c-button pf-m-secondary"
            type="button"
            aria-haspopup="dialog"
            ${modalInvoker(ConfirmationForm, {
                size: PFSize.Medium,
                headline: msg("Export data"),
                body: this.renderBody,
                successMessage: msg("Successfully requested data export"),
                errorMessage: msg("Failed to export data"),
                onConfirm: this.confirmListener,
                onOpen: this.openListener,
                action: msg("Start Export"),
                actionLevel: "pf-m-primary",
                nonSubmittable: !this.can(CapabilitiesEnum.CanSaveReports),
            })}
        >
            ${msg("Export")}
        </button>`;
    }

    //#endregion
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-reports-export-button": ExportButton;
    }
}
