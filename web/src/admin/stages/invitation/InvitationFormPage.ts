import "#admin/stages/invitation/InvitationForm";
import "#elements/forms/FormPage";
import { AKElement } from "#elements/Base";
import { SlottedTemplateResult } from "#elements/types";

import { InvitationRoutes } from "#admin/stages/invitation/invitation.routes";

import { msg } from "@lit/localize";
import { html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { ifDefined } from "lit/directives/if-defined.js";

/**
 * The invitation form as a page of its own, rather than a dialog over the list.
 */
@customElement("ak-invitation-form-page")
export class InvitationFormPage extends AKElement {
    /**
     * Render into the light DOM so the PatternFly page styles cascade, as the outlet's other
     * pages do.
     */
    protected override createRenderRoot(): HTMLElement | DocumentFragment {
        return this;
    }

    /**
     * The invitation to edit. Unset creates one.
     */
    @property({ type: String })
    public pk: string | null = null;

    @property({ type: String, attribute: "page-title" })
    public pageTitle: string | null = null;

    protected override render(): SlottedTemplateResult {
        const listHref = InvitationRoutes.list.href();

        return html`<ak-form-page
            page-title=${this.pageTitle ?? msg("Invitation", { id: "invitations.page-title" })}
            page-icon="pf-icon pf-icon-migration"
            cancel-href=${listHref}
            .successHref=${listHref}
        >
            <ak-invitation-form pk=${ifDefined(this.pk ?? undefined)}></ak-invitation-form>
        </ak-form-page>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-invitation-form-page": InvitationFormPage;
    }
}
