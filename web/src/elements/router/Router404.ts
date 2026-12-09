import "#elements/ak-i";
import PFEmptyState from "@patternfly/patternfly/components/EmptyState/empty-state.css";
import PFTitle from "@patternfly/patternfly/components/Title/title.css";

import { AKElement } from "#elements/Base";
import { toCurrentInterface } from "#elements/router/core/interfaces";

import { msg, str } from "@lit/localize";
import { CSSResult, html, TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

@customElement("ak-router-404")
export class Router404 extends AKElement {
    @property()
    url = "";

    static styles: CSSResult[] = [PFEmptyState, PFTitle];

    render(): TemplateResult {
        return html`<div class="pf-c-empty-state pf-m-full-height">
            <div class="pf-c-empty-state__content">
                <ak-i icon="illustration.not-found" aria-hidden="true"></ak-i>
                <h1 class="pf-c-title pf-m-lg">${msg("Not found")}</h1>
                <div class="pf-c-empty-state__body">
                    ${msg(str`The URL "${this.url}" was not found.`)}
                </div>
                <a href=${toCurrentInterface()} class="pf-c-button pf-m-primary" type="button"
                    >${msg("Return home")}</a
                >
            </div>
        </div>`;
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-router-404": Router404;
    }
}
