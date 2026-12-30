import { renderForm } from "./SAMLProviderImportFormForm.js";

import { aki } from "#common/api/client";
import { SentryIgnoredError } from "#common/sentry/error";

import { Form } from "#elements/forms/Form";

import { ProvidersApi, SAMLProvider } from "@goauthentik/api";

import { msg } from "@lit/localize";
import { customElement } from "lit/decorators.js";

@customElement("ak-provider-saml-import-form")
export class SAMLProviderImportForm extends Form<SAMLProvider> {
    getSuccessMessage(): string {
        return msg("Successfully imported provider.");
    }

    async send(data: SAMLProvider): Promise<unknown> {
        const file = this.files().get("file");

        if (!file) {
            throw new SentryIgnoredError("No form data");
        }

        const signingCertificate = (data as { signingCertificate?: string | null })
            .signingCertificate;

        return aki(ProvidersApi).providersSamlImportMetadataCreate({
            file,
            name: data.name,
            authorizationFlow: data.authorizationFlow || "",
            invalidationFlow: data.invalidationFlow || "",
            signingCertificate: signingCertificate || undefined,
        });
    }

    renderForm() {
        return renderForm();
    }
}

declare global {
    interface HTMLElementTagNameMap {
        "ak-provider-saml-import-form": SAMLProviderImportForm;
    }
}
