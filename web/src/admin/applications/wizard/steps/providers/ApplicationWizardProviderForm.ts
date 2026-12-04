import "#components/ak-number-input";
import "#components/ak-radio-input";
import "#components/ak-switch-input";
import "#components/ak-text-input";
import "#elements/forms/FormGroup";
import "#elements/forms/HorizontalFormElement";

import { AKElement } from "#elements/Base";
import { serializeForm } from "#elements/forms/serialization";

import { ApplicationWizardStyles } from "#admin/applications/wizard/ApplicationWizardFormStepStyles.styles";
import {
    ApplicationTransactionValidationError,
    type ApplicationWizardContext,
    ApplicationWizardStateError,
    type OneOfProvider,
} from "#admin/applications/wizard/steps/providers/shared";

import { snakeCase } from "change-case";

import { CSSResult } from "lit";
import { property, query } from "lit/decorators.js";

export abstract class ApplicationWizardProviderForm<
    P extends OneOfProvider,
    E extends ApplicationWizardStateError = ApplicationTransactionValidationError,
> extends AKElement {
    static styles: CSSResult[] = [...ApplicationWizardStyles];

    public abstract label: string;

    @property({ type: Object, attribute: false })
    public wizard!: ApplicationWizardContext<P, E>;

    @property({ type: Object, attribute: false })
    public errors: E = {} as E;

    @query("form#providerform")
    public form!: HTMLFormElement | null;

    get formValues() {
        if (!this.form) {
            throw new TypeError("Form reference is not set");
        }

        // A horizontal form element already serializes its first named control. Serializing that
        // control again would merge its value twice, and merging concatenates arrays, so each pass
        // through this step doubled every list, such as an OAuth2 provider's property mappings.
        const isSerializedByHorizontalElement = (element: Element) =>
            element.closest("ak-form-element-horizontal")?.querySelector("[name]") === element;

        return serializeForm([
            ...this.form.querySelectorAll("ak-form-element-horizontal"),
            ...Array.from(this.form.querySelectorAll("[data-ak-control]")).filter(
                (element) => !isSerializedByHorizontalElement(element),
            ),
        ]);
    }

    get valid() {
        this.errors = {} as E;

        return !!this.form?.checkValidity();
    }

    errorMessages<T extends Extract<keyof E, string>>(name: T): Array<E[T]> {
        if (name in this.errors) {
            return [this.errors[name]];
        }

        return (
            this.wizard.errors?.provider?.[name] ??
            this.wizard.errors?.provider?.[snakeCase(name) as keyof E] ??
            []
        );
    }
}
