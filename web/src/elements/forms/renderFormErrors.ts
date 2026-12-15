import { pluckErrorDetail } from "#common/errors/network";

import { LitFC } from "#elements/types";

import { msg, str } from "@lit/localize";
import { html, nothing } from "lit";

export interface ErrorDetail {
    string: string;
    code: string;
}

export interface ValidationError {
    [key: string]: any | any;
    nonFieldErrors?: Array<string>;
    code?: string;
}

/**
 * An error originating from a form field.
 */
export type FieldErrorTuple = [fieldName: string, detail: string];

export type ErrorProp = string | Error | ErrorDetail | ValidationError | FieldErrorTuple;

export type FormErrorsProps = {
    errors?: ErrorProp[] | readonly ErrorProp[] | null;
};

function renderError(detail: string) {
    if (!detail) {
        return nothing;
    }

    return html`<p class="pf-c-form__helper-text pf-m-error" role="alert" aria-label=${detail}>
        <span class="pf-c-form__helper-text-icon">
            <i class="fas fa-exclamation-circle" aria-hidden="true"></i> </span
        >${detail}
    </p>`;
}

export const renderFormErrors: LitFC<FormErrorsProps> = (props?: FormErrorsProps) => {
    const { errors } = props ?? {};

    if (!errors?.length) return nothing;

    return errors.flatMap((error) => {
        if (Array.isArray(error) && error.length === 2) {
            const [fieldName, detail] = error;

            return renderError(msg(str`${fieldName}: ${detail}`));
        }

        return renderError(pluckErrorDetail(error));
    });
};
